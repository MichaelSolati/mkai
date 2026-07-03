import http from 'http';
import https from 'https';
import {readFileSync, existsSync} from 'fs';
import path from 'path';
import {fileURLToPath} from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export const SKILL_DIR = path.resolve(__dirname, '..');
export const CONFIG_PATH = path.join(SKILL_DIR, 'config.yaml');
export const CONFIG_EXAMPLE_PATH = path.join(SKILL_DIR, 'config.yaml.example');
export const DEFAULT_HOST = '127.0.0.1';
export const DEFAULT_PORT = 27123;
export const DEFAULT_IDENTITY_PATH = 'identity/me.md';

export const VALID_TYPES = new Set([
  'note', 'meeting', 'decision', 'postmortem', 'rfc', 'runbook', 'project', 'daily', 'reference',
]);
export const VALID_STATUSES = new Set(['draft', 'active', 'review', 'archived']);
export const VALID_OUTCOMES = new Set(['proposed', 'approved', 'rejected', 'superseded']);
export const VALID_PRIORITIES = new Set(['low', 'medium', 'high', 'critical']);

export interface Config {
  host?: string;
  port?: string | number;
  api_key?: string;
  identity_path?: string;
  [key: string]: string | number | undefined;
}

export interface RequestOptions {
  body?: string | Buffer | Record<string, unknown> | unknown[];
  headers?: Record<string, string>;
  accept?: string;
  contentType?: string;
}

export class CLIError extends Error {
  constructor(
    message: string,
    public readonly exitCode: number = 1,
  ) {
    super(message);
    this.name = 'CLIError';
  }
}

export class ConnectionError extends CLIError {
  constructor(message: string) {
    super(message, 3); // exit code 3 = Obsidian offline; hooks detect this silently
  }
}

export function loadConfig(): Config {
  if (!existsSync(CONFIG_PATH)) return {};
  const raw = readFileSync(CONFIG_PATH, 'utf-8');
  const cfg: Config = {};
  for (const line of raw.split('\n')) {
    const stripped = line.trim();
    if (!stripped || stripped.startsWith('#')) continue;
    const m = stripped.match(/^([\w_]+)\s*:\s*(.+)$/);
    if (m) {
      cfg[m[1]] = m[2].trim().replace(/^["']|["']$/g, '');
    }
  }
  return cfg;
}

export function getApiUrl(cfg: Config): string {
  return `http://${cfg.host ?? DEFAULT_HOST}:${cfg.port ?? DEFAULT_PORT}`;
}

export function getApiKey(cfg: Config): string | undefined {
  return cfg.api_key;
}

export function getIdentityPath(cfg: Config): string {
  return cfg.identity_path ?? DEFAULT_IDENTITY_PATH;
}

export class ObsidianClient {
  constructor(
    public readonly apiUrl: string,
    public readonly apiKey: string,
  ) {}

  async request(
    method: string,
    urlPath: string,
    options: RequestOptions = {},
  ): Promise<unknown> {
    const {body, headers = {}, accept = 'application/json', contentType} = options;

    const baseUrl = this.apiUrl.replace(/\/$/, '');
    // Split at ? so query strings pass through intact; only encode # which breaks URL parsing
    const qIdx = urlPath.indexOf('?');
    const pathPart = qIdx === -1 ? urlPath : urlPath.slice(0, qIdx);
    const queryPart = qIdx === -1 ? '' : urlPath.slice(qIdx);
    const fullUrl = new URL(baseUrl + pathPart.replace(/#/g, '%23') + queryPart);

    const reqHeaders: Record<string, string> = {
      Authorization: `Bearer ${this.apiKey}`,
      Accept: accept,
      ...headers,
    };

    let bodyData: string | Buffer | undefined;
    if (body !== undefined) {
      if (typeof body === 'string') {
        bodyData = body;
        reqHeaders['Content-Type'] = contentType ?? 'text/markdown';
      } else if (Buffer.isBuffer(body)) {
        bodyData = body;
      } else {
        bodyData = JSON.stringify(body);
        reqHeaders['Content-Type'] = contentType ?? 'application/json';
      }
      if (contentType) reqHeaders['Content-Type'] = contentType;
      if (bodyData !== undefined) {
        reqHeaders['Content-Length'] = String(Buffer.byteLength(bodyData));
      }
    }

    const isHttps = fullUrl.protocol === 'https:';
    const transport = isHttps ? https : http;

    return new Promise((resolve, reject) => {
      const reqOptions: http.RequestOptions = {
        hostname: fullUrl.hostname,
        port: fullUrl.port || (isHttps ? 443 : 80),
        path: fullUrl.pathname + fullUrl.search,
        method,
        headers: reqHeaders,
        ...(isHttps ? {rejectUnauthorized: false} : {}),
      };

      const req = transport.request(reqOptions, res => {
        let data = '';
        res.on('data', (chunk: Buffer) => (data += chunk.toString()));
        res.on('end', () => {
          const status = res.statusCode ?? 0;
          if (status >= 400) {
            const snippet = data.slice(0, 500);
            reject(new CLIError(`HTTP ${status}: ${snippet}`));
            return;
          }
          try {
            resolve(JSON.parse(data));
          } catch {
            resolve(data);
          }
        });
      });

      req.setTimeout(5000, () => {
        req.destroy();
        reject(
          new ConnectionError(
            'Request Timeout: Obsidian took too long to respond. The app might be frozen or closed.',
          ),
        );
      });

      req.on('error', (err: NodeJS.ErrnoException) => {
        const msg = err.message ?? String(err);
        if (msg.includes('ECONNREFUSED') || msg.includes('ENOTFOUND')) {
          reject(
            new ConnectionError(
              `Connection Error: Obsidian Local REST API is unreachable. Is Obsidian running and the plugin enabled? (${msg})`,
            ),
          );
        } else {
          reject(new ConnectionError(`Connection Error: ${msg}`));
        }
      });

      if (bodyData !== undefined) req.write(bodyData);
      req.end();
    });
  }
}

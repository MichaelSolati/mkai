# Code, commands, and samples

Source: https://developers.google.com/style/code-samples,
https://developers.google.com/style/code-syntax,
https://developers.google.com/style/placeholders,
https://developers.google.com/style/api-reference-comments

## Code samples

- Follow the indentation rules of the sample's own language — usually spaces
  instead of tabs, two spaces per level, though some contexts use four spaces
  or tabs. This applies to code samples, not command-line syntax.
- Wrap lines at 80 characters. Wrap tighter if you expect a narrow browser
  window or a printed page.
- Mark code as preformatted: a `pre` element in HTML, or every line indented
  four spaces in Markdown.
- Show an omission with a comment in the sample's own language. Don't use
  three dots or an ellipsis character for this, and don't make a code block
  with an omission click-to-copy.
- Introduce a code sample with a full sentence. End that sentence with a
  colon if the sample follows immediately; end with a period if something
  else (like a note) sits between the sentence and the sample, or if the
  sentence's own ending isn't directly about the sample.

## Command-line syntax

- Link to the full command reference from the sentence that introduces a
  command — don't repeat every argument in prose when the reference already
  covers it. In non-reference content, use as few optional arguments as you
  can.
- Give a click-to-copy example the reader can run unedited. Keep the
  characters that indicate optional or repeated arguments (`[]`, `{}`, `|`,
  `...`) out of click-to-copy blocks — they can break the command if a reader
  copies them by mistake. Instead, trim the example to the common case, split
  variants into separate blocks, or cover options in separate sections, and
  always link to the reference for the full argument list.
- Format a command block with a `pre` element in HTML or a fenced code block
  in Markdown. When a line runs long, break before a hyphen, underscore, or
  quotation mark, indent the continuation four spaces, and end every line but
  the last with the shell's continuation character (`\` on Linux/Cloud
  Shell, `^` on Windows) — a command without it won't run.
- Square brackets mark an optional argument, curly braces plus pipes mark a
  mutually-exclusive choice, and three dots with no spaces mark an argument
  that can repeat. Example: `gcloud dns GROUP [GLOBAL_FLAG]` — the group is
  required, the flag isn't.
- For multi-line terminal input, prefix each line with the prompt symbol
  (`$`). Skip the prompt on a single-line command unless the surrounding
  doc mixes single- and multi-line commands, in which case use it
  everywhere for consistency. Don't show the working-directory path in the
  prompt. Add a new prompt indicator when the command context changes, such
  as switching from a local shell to a remote one.
- Put input and output in separate code blocks when a doc mixes both.
- Show command output only when it adds value — the reader needs to copy a
  value from it or verify something in it. Introduce output with "The output
  is similar to the following:" or "The output is the following:" and mark
  an omitted line with three dots on its own line, never the ellipsis
  character.
- Describe what a Linux or gcloud command does rather than naming every
  syntax element, unless the reader genuinely needs that vocabulary. In the
  gcloud CLI, call the pieces after the command or group name "flags"; use
  "option" as an informal catchall when you don't want to introduce
  specialized terms. For Linux signal names (`SIGKILL`, `SIGTERM`, and
  similar), use the exact signal name and don't substitute a synonym like
  "cancel" or "stop."

## Placeholders

- A placeholder stands for a value the reader supplies (or, in output, a
  value that varies) — give it a descriptive name, not a bare `x` or string
  of `x`'s. An exception: a fixed convention like `xx` for an HTTP status
  code family is fine.
- Write placeholder text in uppercase with underscores between words —
  `PROJECT_ID`, not `project-id` or `projectId`. Don't add a possessive like
  `MY_` or `YOUR_` to a placeholder name.
- Mark a placeholder distinctly from surrounding literal text: in HTML, wrap
  it in a `var` element (nested inside `code` if it's part of a code token);
  in Markdown, wrap it in backticks with an asterisk just outside each
  backtick for inline text, or leave it unstyled inside a fenced code block
  (fences don't support inline formatting).
- Explain a placeholder the first time you use it. Repeat the explanation
  later only if the document is long, introduces many placeholders, or isn't
  meant to be read start to finish.
- For a single placeholder, follow the sample with one sentence: "Replace
  `PLACEHOLDER` with ...". For two or more, introduce a list with "Replace
  the following:", list them in the order they appear in the command, and
  describe each as `PLACEHOLDER_NAME`: description starting with a lowercase
  letter.
- For placeholders that show up in sample output, use the same `var` markup
  and introduce the list with "This output includes the following values:"
  instead of "Replace the following:".

## API reference comments

- A full API reference needs a description for every class, interface,
  struct, constant, field, enum, typedef, and method — including each
  method's parameters, return value, and exceptions.
- Lead each class or interface page with a short code sample (roughly 5-20
  lines). Put every API name, class, method, constant, parameter, and string
  literal in code font, and link names to their reference page where
  possible.
- Match a class name's exact spelling and casing from the code. Don't
  pluralize a class name to talk about instances of it — say "Activity
  instances," not "Activities" — unless the class name is also an ordinary
  English word, in which case the lowercase word is fine outside code font.
- Open a class description with one distinctive sentence stating its
  purpose — something the name and signature don't already tell the reader.
  Don't restate the class name or write "this class does...", and don't put
  a period before the sentence actually ends (some doc generators cut the
  summary at the first period, so write "for example" instead of "e.g.").
- Open a method description with a verb naming the action: "Adds...",
  "Returns...", "Checks whether..." for a boolean getter, "Gets..." for any
  other getter, "Sets...", "Deletes...", "Registers...", or "Creates..." for
  a constructor-like convenience method. Use present tense throughout.
- For parameters: capitalize the first word and end with a period. Start a
  non-boolean parameter's description with "The" or "A." For a boolean that
  tells the API what to do, describe both the true and false behavior; for
  one that reports existing state, use "True if ...; false otherwise" and
  leave "true"/"false" out of code font. Note the default value with a
  line starting "Default:".
- For return values: start with "The ..." unless the return type is
  boolean, in which case use "True if ...; false otherwise." Keep the
  return description brief and put the deeper explanation in the class
  description.
- For exceptions, start with "If ..." when the generator already inserts the
  word "Throws," or "Thrown when ..." otherwise.
- When you deprecate something, say what to use instead (and which version
  introduced the deprecation, if you track those) — put that in the first
  sentence, since summaries and indexes usually show only the first
  sentence.

## Full guide

https://developers.google.com/style/code-samples
https://developers.google.com/style/code-syntax
https://developers.google.com/style/placeholders
https://developers.google.com/style/api-reference-comments

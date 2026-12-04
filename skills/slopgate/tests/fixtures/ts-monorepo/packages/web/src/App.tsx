import {label} from './label';

export function App({name}: {name: string}) {
  return <h1>{label(name)}</h1>;
}

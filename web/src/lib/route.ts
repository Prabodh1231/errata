import { isApplicationId } from './vocab.ts';

// Hash routes: #/dashboard, #/explore/<id>, #/case/<app_id>, #/timeline/<app_id>, #/workflow/<app_id>.

export type Screen = 'dashboard' | 'explore' | 'case' | 'timeline' | 'workflow';

export interface Route {
  screen: Screen;
  /** The application the case, timeline and workflow screens look at. */
  app: string;
  /** The node the explorer starts from. */
  node: string;
}

export const DEFAULT_APP = 'SCH-1024';
export const DEFAULT_ROUTE: Route = { screen: 'case', app: DEFAULT_APP, node: DEFAULT_APP };

const SCREENS: Screen[] = ['dashboard', 'explore', 'case', 'timeline', 'workflow'];

/** Parse location.hash, keeping `prev`'s ids for screens the hash does not name. */
export function readHash(hash: string, prev: Route): Route {
  const m = /^#\/([a-z]+)(?:\/([^?#]+))?/.exec(hash);
  if (!m || !SCREENS.includes(m[1] as Screen)) return hash ? prev : DEFAULT_ROUTE;
  const screen = m[1] as Screen;
  const id = m[2] ? decodeURIComponent(m[2]).trim() : null;
  if (screen === 'dashboard') return { ...prev, screen };
  if (screen === 'explore') return { ...prev, screen, node: id ?? prev.node };
  return { ...prev, screen, app: id ?? prev.app };
}

export function hrefOf(screen: Screen, id?: string | null): string {
  if (screen === 'dashboard' || !id) return `#/${screen}`;
  return `#/${screen}/${encodeURIComponent(id)}`;
}

export const hashOf = (r: Route): string =>
  r.screen === 'dashboard' ? '#/dashboard' : hrefOf(r.screen, r.screen === 'explore' ? r.node : r.app);

/** Where an id opens: applications go to their case file, everything else to the explorer. */
export const hrefForId = (id: string) => (isApplicationId(id) ? hrefOf('case', id) : hrefOf('explore', id));

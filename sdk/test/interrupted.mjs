import { recoveryRoute, recoveryScope } from "../dist/index.js";

// Independent operator with a shorter requested endpoint. The original
// operators cannot reserve their path or prevent this publication.
export function interrupted(trial) {
  const { address, bootstrap, input, links, points, route, statuses } = trial;
  const first = points[0];
  const shorter = recoveryRoute({ ...input, links: links[0], destination: first.blockRoot }).next(statuses[2]);
  const current = structuredClone(statuses[2]);
  current.published = first;
  current.scope = recoveryScope(31337n, address, bootstrap, first);
  current.publishedThrough = 20747;
  current.days[1].authorized = points[1].rosterRoot;
  current.days[1].progress = current.days[2].progress = null;
  const resumed = structuredClone(current);
  resumed.days[2].progress = statuses[2].days[2].progress;
  return { current, resumed, calls: [shorter.data, route.next(current).data, route.next(resumed).data] };
}

// Very small hash routing (#/new, #/claims/:id), so no router library is needed.
import { useEffect, useState } from 'react';

/** The part of the URL after "#", for example "/claims/65f…". */
export function useRoute(): string {
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/');
  useEffect(() => {
    const onChange = () => setRoute(window.location.hash.slice(1) || '/');
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}

export function goTo(path: string) {
  window.location.hash = path;
}

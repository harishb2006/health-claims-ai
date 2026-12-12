// The left menu with links to Claims, New claim and Policies.
const LINKS = [
  { path: '/', icon: '⌂', label: 'Claims' },
  { path: '/new', icon: '＋', label: 'New claim' },
  { path: '/policies', icon: '▤', label: 'Policies' },
];

export function Sidebar({ route }: { route: string }) {
  const active = route.startsWith('/claims/') ? '/' : route;
  return (
    <nav className="rail" aria-label="Main">
      <span className="mark" aria-hidden="true">✚</span>
      {LINKS.map((link) => (
        <a key={link.path} href={`#${link.path}`} aria-current={active === link.path ? 'page' : undefined}>
          <span aria-hidden="true">{link.icon}</span>
          {link.label}
        </a>
      ))}
    </nav>
  );
}

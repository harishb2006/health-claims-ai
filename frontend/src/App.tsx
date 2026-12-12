// The app shell: sidebar, top bar, and the page that matches the URL.
// The policy list is loaded once here because two pages need it.
import { useCallback, useEffect, useState } from 'react';
import { Sidebar } from './components/Sidebar.tsx';
import { ClaimDetailPage } from './pages/ClaimDetailPage.tsx';
import { ClaimsListPage } from './pages/ClaimsListPage.tsx';
import { NewClaimPage } from './pages/NewClaimPage.tsx';
import { PoliciesPage } from './pages/PoliciesPage.tsx';
import { fetchPolicies } from './services/api.ts';
import { useRoute } from './services/route.ts';
import type { PolicySummary } from './types/claims.ts';
import './pages/workspace.css';

export function App() {
  const route = useRoute();
  const [policies, setPolicies] = useState<PolicySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadPolicies = useCallback(
    () =>
      fetchPolicies()
        .then((catalog) => {
          setPolicies(catalog.policies);
          setError(null);
        })
        .catch((err: Error) => setError(err.message))
        .finally(() => setLoading(false)),
    [],
  );

  useEffect(() => {
    void loadPolicies();
  }, [loadPolicies]);

  function choosePage() {
    if (route === '/new') {
      return <NewClaimPage policies={policies} policyError={error} />;
    }
    if (route === '/policies') {
      return <PoliciesPage policies={policies} loading={loading} error={error} reload={loadPolicies} />;
    }
    if (route.startsWith('/claims/')) {
      const id = route.slice('/claims/'.length);
      return <ClaimDetailPage key={id} recordId={id} />;
    }
    return <ClaimsListPage />;
  }

  return (
    <div className="workspace">
      <Sidebar route={route} />
      <div className="workmain">
        <header className="topbar">
          <div className="topbar-left">
            <strong>ClaimsAI</strong>
            <span className="muted">Healthcare claims adjudication</span>
          </div>
          <span className="demo-pill">Synthetic data only</span>
        </header>
        <main>{choosePage()}</main>
      </div>
    </div>
  );
}

export default App;

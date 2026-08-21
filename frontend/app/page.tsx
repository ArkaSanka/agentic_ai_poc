"use client";

import "@copilotkit/react-core/v2/styles.css";
import "./globals.css";
import { useCallback, useEffect, useState } from "react";
import { CopilotKit, CopilotSidebar, useAgent } from "@copilotkit/react-core/v2";
import { AccountBalance } from "@/components/AccountBalance";
import { LoginForm } from "@/components/LoginForm";
import { AuthProvider, useAuth } from "@/lib/auth";

const RUNTIME_URL =
  process.env.NEXT_PUBLIC_COPILOTKIT_RUNTIME_URL ?? "http://localhost:3001/copilotkit";
const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";

interface AccountSummary {
  id: number;
}

// Renders nothing — its only job is subscribing to the chat agent's run
// lifecycle so the dashboard can refetch balances right after a chat-driven
// transfer completes. Must render inside <CopilotKit>, since useAgent() needs
// that provider's context; Dashboard itself can't call it directly because it
// conditionally renders the provider only once the user is logged in.
function TransferWatcher({ onRunFinalized }: { onRunFinalized: () => void }) {
  const { agent, isReady } = useAgent();

  useEffect(() => {
    if (!isReady) return;
    const subscription = agent.subscribe({ onRunFinalized });
    return () => subscription.unsubscribe();
  }, [agent, isReady, onRunFinalized]);

  return null;
}

function Dashboard() {
  const { token, user, logout } = useAuth();
  const [accountIds, setAccountIds] = useState<number[]>([]);
  const [refreshKey, setRefreshKey] = useState(0);
  const handleRunFinalized = useCallback(() => setRefreshKey((k) => k + 1), []);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;

    fetch(`${BACKEND_URL}/users/me/accounts`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error("failed to load accounts"))))
      .then((accounts: AccountSummary[]) => {
        if (!cancelled) setAccountIds(accounts.map((a) => a.id));
      })
      .catch(() => {
        if (!cancelled) setAccountIds([]);
      });

    return () => {
      cancelled = true;
    };
  }, [token, refreshKey]);

  if (!token) {
    return (
      <main className="dashboard">
        <h1>SimpleBank AI</h1>
        <LoginForm />
      </main>
    );
  }

  return (
    // `properties` is forwarded to the agent as RunAgentInput.forwardedProps
    // — see copilotkit_runtime/temporalAgent.ts, which reads sessionToken
    // from it to scope the chat session and authenticate banking actions as
    // this specific user rather than a trusted-service call. enableInspector
    // defaults to true — it's what actually renders the floating icon
    // anchored top-right (inspectorDefaultAnchor's default), not anything on
    // CopilotSidebar itself.
    <CopilotKit
      runtimeUrl={RUNTIME_URL}
      useSingleEndpoint={false}
      properties={{ sessionToken: token }}
      enableInspector={false}
    >
      <TransferWatcher onRunFinalized={handleRunFinalized} />
      <main className="dashboard">
        <div className="dashboard-header">
          <h1>SimpleBank AI</h1>
          <div>
            <span className="dashboard-user">{user?.full_name}</span>
            <button type="button" className="auth-toggle" onClick={logout}>
              Log out
            </button>
          </div>
        </div>
        {accountIds.map((id) => (
          <AccountBalance key={id} accountId={id} token={token} refreshKey={refreshKey} />
        ))}
      </main>
      <CopilotSidebar />
    </CopilotKit>
  );
}

export default function Home() {
  return (
    <AuthProvider>
      <Dashboard />
    </AuthProvider>
  );
}

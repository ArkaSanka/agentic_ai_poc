"use client";

import { useEffect, useState } from "react";

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000";

interface AccountResponse {
  account: {
    id: number;
    balance: number;
    currency: string;
  };
}

export function AccountBalance({
  accountId,
  token,
  refreshKey = 0,
}: {
  accountId: number;
  token: string;
  // Bumping this re-triggers the fetch below — see TransferWatcher in
  // frontend/app/page.tsx, which increments it when a chat-driven transfer
  // finishes. Without this, the balance shown here only ever reflects
  // whatever it was on mount, since nothing else connects the chat sidebar's
  // data flow to this component's.
  refreshKey?: number;
}) {
  const [data, setData] = useState<AccountResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    // Authorization header is what lets the backend enforce that this
    // account actually belongs to the logged-in caller (require_service_or_user
    // in backend/app/security/auth.py) — an unauthenticated request here would
    // return any account's balance, not just the caller's own.
    fetch(`${BACKEND_URL}/accounts/${accountId}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => {
        if (!res.ok) throw new Error(`account ${accountId} not found`);
        return res.json();
      })
      .then((json: AccountResponse) => {
        if (!cancelled) setData(json);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      });

    return () => {
      cancelled = true;
    };
  }, [accountId, token, refreshKey]);

  if (error) {
    return (
      <div className="account-card">
        <div className="label">Account {accountId}</div>
        <div>{error}</div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="account-card">
        <div className="label">Account {accountId}</div>
        <div>Loading…</div>
      </div>
    );
  }

  const dollars = (data.account.balance / 100).toFixed(2);

  return (
    <div className="account-card">
      <div className="label">Account {data.account.id}</div>
      <div className="balance">
        ${dollars} {data.account.currency}
      </div>
    </div>
  );
}

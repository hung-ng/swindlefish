import { useEffect, useState } from "react";
import type { AccountIdentity, Site } from "../useReview";
import { SitePicker } from "./SitePicker";

interface AccountFormProps {
  site: Site;
  username: string;
  busy: boolean;
  onLoadAccount: (account: AccountIdentity) => Promise<boolean>;
  idPrefix?: string;
}

/**
 * A draft account form that never relabels the active game list while edited.
 * The parent decides whether a successful load changes the visible view.
 */
export function AccountForm({
  site,
  username,
  busy,
  onLoadAccount,
  idPrefix = "account",
}: AccountFormProps) {
  const [draftSite, setDraftSite] = useState<Site>(site);
  const [draftUsername, setDraftUsername] = useState(username);

  useEffect(() => {
    setDraftSite(site);
    setDraftUsername(username);
  }, [site, username]);

  const siteId = `${idPrefix}-site`;
  const usernameId = `${idPrefix}-username`;

  return (
    <form
      className="account-form"
      autoComplete="off"
      aria-busy={busy}
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || draftUsername.trim().length === 0) return;
        void onLoadAccount({
          site: draftSite,
          username: draftUsername.trim(),
        });
      }}
    >
      <SitePicker
        id={siteId}
        name="site"
        value={draftSite}
        disabled={busy}
        onChange={setDraftSite}
      />

      <label className="visually-hidden" htmlFor={usernameId}>
        Username
      </label>
      <input
        id={usernameId}
        name="username"
        value={draftUsername}
        type="text"
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="none"
        spellCheck={false}
        placeholder="e.g. knightowl…"
        required
        onChange={(event) => setDraftUsername(event.target.value)}
      />

      <button
        type="submit"
        className="account-submit"
        disabled={busy}
      >
        {busy ? "Finding games…" : "Find my games"}
      </button>
    </form>
  );
}

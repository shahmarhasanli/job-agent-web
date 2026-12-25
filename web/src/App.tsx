import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { api, errorText, type Account } from "./api";
import { useI18n, type Text } from "./i18n";
import { Application } from "./applications/Application";
import { Applications } from "./applications/Applications";
import { AccountPage } from "./pages/AccountPage";
import { AdminPage } from "./pages/AdminPage";
import { LegalLinks, legalName, LegalPage } from "./legal/Legal";
import { Guide } from "./guide/Guide";
import { SignIn } from "./pages/SignIn";
import { Button, Notice } from "./parts";

export function App() {
  const { t, setLanguage } = useI18n();
  const navigate = useNavigate();
  const legal = legalName(useLocation().pathname);
  const [account, setAccount] = useState<Account | null>();
  const [error, setError] = useState<Text | null>(null);
  const [deleted, setDeleted] = useState(false);

  const load = useCallback(async () => {
    const found = await api.account();
    setAccount(found);
    if (found) {
      setLanguage(found.language);
      setDeleted(false);
    }
  }, [setLanguage]);
  const start = useCallback(() => {
    setError(null);
    load().catch((e) => setError(errorText(e)));
  }, [load]);
  useEffect(start, [start]);

  if (legal) return <LegalPage name={legal} />;
  if (error) {
    return (
      <main className="page">
        <Notice kind="error">{t(error)}</Notice>
        <Button onClick={start}>{t("error_retry")}</Button>
      </main>
    );
  }
  if (account === undefined) {
    return (
      <p className="loading" role="status">
        {t("loading")}
      </p>
    );
  }
  if (account === null) return <SignIn onSignedIn={load} deleted={deleted} />;

  function signedOut(wasDeleted: boolean) {
    setDeleted(wasDeleted);
    setAccount(null);
    void navigate("/", { replace: true });
  }

  return (
    <div className="shell">
      <header className="top">
        <Link className="brand" to="/">
          {t("brand")}
        </Link>
        <nav>
          <NavLink to="/" end>
            {t("nav_home")}
          </NavLink>
          <NavLink to="/applications">{t("nav_applications")}</NavLink>
          <NavLink to="/profile">{t("nav_profile")}</NavLink>
          <NavLink to="/account">{t("nav_account")}</NavLink>
        </nav>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<Guide key="home" done="matches" />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/:id" element={<Application />} />
          <Route path="/profile" element={<Guide key="profile" done="profile" />} />
          <Route path="/account" element={<AccountPage account={account} onSignedOut={signedOut} />} />
          {account.admin && <Route path="/admin" element={<AdminPage />} />}
          <Route
            path="*"
            element={
              <>
                <h1>{t("notfound_title")}</h1>
                <p className="lead">{t("notfound_text")}</p>
                <Link to="/">{t("notfound_home")}</Link>
              </>
            }
          />
        </Routes>
      </main>
      <LegalLinks />
    </div>
  );
}

import { useRef, useState } from "react";
import { Link } from "react-router";
import { api, type Account } from "../api";
import { useI18n } from "../i18n";
import { Button, LanguagePicker, Notice, useAction } from "../parts";

type Props = { account: Account; onSignedOut: (deleted: boolean) => void };

export function AccountPage({ account, onSignedOut }: Props) {
  const { t } = useI18n();
  const [saved, setSaved] = useState(false);
  const language = useAction();
  const download = useAction();
  const leaving = useAction();
  const deleting = useAction();
  const dialog = useRef<HTMLDialogElement>(null);

  async function save() {
    const url = URL.createObjectURL(await api.data());
    const link = Object.assign(document.createElement("a"), { href: url, download: "my-data.json" });
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      <h1>{t("account_title")}</h1>
      {account.admin && <Link to="/admin">{t("admin_title")}</Link>}
      <section>
        <div>
          <h2>{t("account_email")}</h2>
          <p className="email">{account.email}</p>
        </div>
        <Button
          kind="quiet"
          busy={leaving.busy && t("account_signout")}
          onClick={async () => {
            if (await leaving.run(api.signOut)) onSignedOut(false);
          }}
        >
          {t("account_signout")}
        </Button>
        {leaving.error && <Notice kind="error">{t(leaving.error)}</Notice>}
      </section>
      <section>
        <h2>{t("language")}</h2>
        <LanguagePicker
          onChange={async (value) => {
            setSaved(false);
            setSaved(await language.run(() => api.setLanguage(value)));
          }}
        />
        {saved && <Notice kind="good">{t("account_language_saved")}</Notice>}
        {language.error && <Notice kind="error">{t(language.error)}</Notice>}
      </section>
      <section>
        <div>
          <h2>{t("account_data_title")}</h2>
          <p>{t("account_data_text")}</p>
        </div>
        <Button kind="quiet" busy={download.busy && t("loading")} onClick={() => download.run(save)}>
          {t("account_download")}
        </Button>
        {download.error && <Notice kind="error">{t(download.error)}</Notice>}
      </section>
      <section>
        <div>
          <h2>{t("account_delete_title")}</h2>
          <p>{t("account_delete_text")}</p>
        </div>
        <Button kind="danger" onClick={() => dialog.current?.showModal()}>
          {t("account_delete")}
        </Button>
      </section>
      <dialog ref={dialog} aria-labelledby="delete-title">
        <h2 id="delete-title">{t("account_delete_ask")}</h2>
        <p>{t("account_delete_text")}</p>
        <p className="email">{account.email}</p>
        {deleting.error && <Notice kind="error">{t(deleting.error)}</Notice>}
        <div className="row">
          <Button kind="quiet" autoFocus disabled={deleting.busy} onClick={() => dialog.current?.close()}>
            {t("cancel")}
          </Button>
          <Button
            kind="danger"
            busy={deleting.busy && t("account_deleting")}
            onClick={async () => {
              if (await deleting.run(api.deleteAccount)) onSignedOut(true);
            }}
          >
            {t("account_delete_yes")}
          </Button>
        </div>
      </dialog>
    </>
  );
}

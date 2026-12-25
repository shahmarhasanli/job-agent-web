import { useRef, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import type { StepProps } from "./Guide";

/** The uploaded file: download it, have it read again or delete it. */
export function StoredCv({ state, next, refresh, go }: StepProps) {
  const { t, language } = useI18n();
  const { busy, error, setError, run } = useAction();
  const [asking, setAsking] = useState<"read" | "delete">("read");
  const dialog = useRef<HTMLDialogElement>(null);
  const file = state.cv_file;

  if (!file) {
    return (
      <section>
        <div>
          <h2>{t("file_title")}</h2>
          <p>{t("file_none")}</p>
        </div>
        <Button kind="quiet" onClick={() => go("cv")}>
          {t("file_add")}
        </Button>
      </section>
    );
  }

  async function download() {
    const url = URL.createObjectURL(await api.cv());
    Object.assign(document.createElement("a"), { href: url, download: `cv.${file!.kind}` }).click();
    URL.revokeObjectURL(url);
  }
  const read = () =>
    run(async () => {
      await api.readCvAgain();
      await next();
    });
  const remove = () =>
    run(async () => {
      await api.deleteCv();
      await refresh();
    });
  function ask(what: "read" | "delete") {
    setError(null);
    setAsking(what);
    dialog.current?.showModal();
  }

  return (
    <section>
      <div>
        <h2>{t("file_title")}</h2>
        <p>
          {t("file_about", {
            kind: file.kind === "pdf" ? "PDF" : "Word",
            date: new Date(file.saved_at).toLocaleDateString(language),
          })}
        </p>
      </div>
      <div className="row">
        <Button kind="quiet" disabled={busy} onClick={() => run(download)}>
          {t("file_download")}
        </Button>
        <Button kind="quiet" disabled={busy} onClick={() => (state.facts.length > 0 ? ask("read") : read())}>
          {t("file_read")}
        </Button>
        <Button kind="danger" disabled={busy} onClick={() => ask("delete")}>
          {t("file_delete")}
        </Button>
      </div>
      {error && <Notice kind="error">{t(error)}</Notice>}
      <dialog ref={dialog} aria-labelledby="file-ask">
        <h2 id="file-ask">{t(`file_${asking}_ask`)}</h2>
        <p>{t(`file_${asking}_text`)}</p>
        <div className="row">
          <Button kind="quiet" autoFocus onClick={() => dialog.current?.close()}>
            {t("cancel")}
          </Button>
          <Button
            kind={asking === "delete" ? "danger" : "main"}
            onClick={() => {
              dialog.current?.close();
              void (asking === "delete" ? remove() : read());
            }}
          >
            {t(`file_${asking}_yes`)}
          </Button>
        </div>
      </dialog>
    </section>
  );
}

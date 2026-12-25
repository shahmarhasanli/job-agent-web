import { useI18n } from "../i18n";

export function Home() {
  const { t } = useI18n();
  return (
    <>
      <h1>{t("home_title")}</h1>
      <p className="lead">{t("home_text")}</p>
    </>
  );
}

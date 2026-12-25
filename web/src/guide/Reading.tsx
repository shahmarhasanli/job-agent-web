import { useEffect, useState } from "react";
import { useI18n, type Text } from "../i18n";
import { Title } from "./Guide";

const LINES: Text[] = ["reading_1", "reading_2", "reading_3", "reading_4"];

export function Reading() {
  const { t } = useI18n();
  const [line, setLine] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setLine((n) => Math.min(n + 1, LINES.length - 1)), 15_000);
    return () => clearInterval(timer);
  }, []);
  return (
    <>
      <Title title="reading_title">{t("reading_text")}</Title>
      <div className="working" role="status">
        <span className="spinner" aria-hidden="true" />
        {t(LINES[line]!)}
      </div>
    </>
  );
}

import { useI18n } from "../i18n";
import { Copy } from "../parts";
import { Claims, Downloads, type PartProps } from "./Application";
import { TextBox } from "./TextBox";

export function LetterEditor({ state, busy, unseen, save, settled, approve }: PartProps) {
  const { t } = useI18n();
  const { letter } = state.draft!;
  const words = state.unsupported.letter;
  return (
    <section className="part">
      <h2>{t("app_letter")}</h2>
      <p>{t(letter ? "app_letter_text" : "app_letter_none")}</p>
      <TextBox
        label={t("app_letter")}
        hidden
        rows={letter ? 14 : 4}
        value={letter}
        save={(value) => void save({ letter: value })}
      />
      <Claims words={words} approve={approve} />
      {letter && (
        <>
          <Downloads id={state.job.id} document="letter" blocked={!!words || unseen} settled={settled} />
          {!words && <Copy text={state.letter_to_copy} disabled={busy || unseen} />}
        </>
      )}
    </section>
  );
}

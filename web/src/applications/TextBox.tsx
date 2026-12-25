import { useEffect, useId, useState } from "react";

/** A text that is saved when the person leaves it. */
export function TextBox({
  label,
  hidden,
  value,
  rows,
  disabled,
  save,
}: {
  label: string;
  /** The label is only for screen readers. */
  hidden?: boolean;
  value: string;
  rows: number;
  disabled?: boolean;
  save: (value: string) => void;
}) {
  const id = useId();
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <div className="field">
      {!hidden && <label htmlFor={id}>{label}</label>}
      <textarea
        id={id}
        aria-label={hidden ? label : undefined}
        rows={rows}
        value={text}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => text !== value && save(text)}
      />
    </div>
  );
}

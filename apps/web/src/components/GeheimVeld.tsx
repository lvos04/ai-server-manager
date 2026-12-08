import type { Ref } from "react";
import { Field } from "@/components/Field";

/** GeheimVeld (C-39): password, nooit vooringevuld of teruggetoond; ongecontroleerd, de waarde leeft alleen in het veld. */
export function GeheimVeld({ id, label, help, error, inputRef, autoComplete = "off" }: { id: string; label: string; help?: string; error?: string; inputRef: Ref<HTMLInputElement>; autoComplete?: string }) {
  return (
    <Field id={id} label={label} help={help} error={error}>
      {(a) => <input {...a} ref={inputRef} type="password" name={id} autoComplete={autoComplete} data-lpignore="true" data-1p-ignore="true" data-bwignore="true" spellCheck={false} autoCapitalize="none" />}
    </Field>
  );
}

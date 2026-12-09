"use client";

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { space } from "@/components/ui/tokens";
import { previewReferenceUpload, saveReferenceUpload } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.referenceUpload;

export function ReferenceUpload({ shipperId, basis, unsaved }: {
  shipperId: string;
  basis: string;
  unsaved: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [model, setModel] = useState("");
  const [record, setRecord] = useState("");
  const [approved, setApproved] = useState("");
  const [plan, setPlan] = useState<Awaited<ReturnType<typeof previewReferenceUpload>> | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  if (basis !== "model" && basis !== "record") return null;

  const byModel = basis === "model";
  const needsRecord = !byModel || files.some((file) => /\.json$/i.test(file.name));
  const needsDate = byModel && files.some((file) => / 시험성적서\.json$/i.test(file.name));
  const ready = files.length > 0 && (!byModel || model.trim()) && (!needsRecord || record.trim()) && (!needsDate || approved);

  function clearPreview() {
    setPlan(null);
    setMessage("");
  }

  function selectFiles(next: File[]) {
    setFiles(next);
    const sheets = next.filter((file) => /\.xlsx$/i.test(file.name));
    const records = new Set(next.flatMap((file) => {
      const match = /^(\d{12}) (?:수입신고서|시험성적서)\.json$/i.exec(file.name);
      return match ? [match[1]] : [];
    }));
    setModel(byModel && sheets.length === 1 ? sheets[0].name.replace(/\.xlsx$/i, "") : "");
    setRecord(records.size === 1 ? [...records][0] : "");
    setApproved("");
    clearPreview();
  }

  async function submit(save: boolean) {
    if (busy || !shipperId || unsaved || !ready || (save && !plan)) return;
    const input = { names: files.map((file) => file.name), model: model.trim(), record: record.trim(), approved: needsDate ? approved : null };
    setBusy(true);
    setMessage("");
    try {
      if (save && plan) {
        const result = await saveReferenceUpload(shipperId, input, files, plan.key);
        setMessage(T.done(result.saved, result.already));
        setPlan(null);
      } else {
        setPlan(await previewReferenceUpload(shipperId, input));
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : T.failed);
      setPlan(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ marginTop: space.xs }}>
      <Button small disabled={unsaved || !shipperId || busy} onClick={() => setOpen(!open)}>
        {open ? T.close : T.open}
      </Button>
      {open && !unsaved && (
        <fieldset disabled={busy} style={{ marginTop: space.xs }}>
          <legend>{T.legend}</legend>
          <p>{T.scope}</p>
          <p>{byModel ? T.byModel : T.byRecord}</p>
          <p>{T.unclear}</p>
          <div><label>{T.files} <input type="file" multiple accept={byModel ? ".json,.xlsx" : ".json,.pdf,.png,.jpg,.jpeg,.xlsx"}
            onChange={(event) => selectFiles(Array.from(event.target.files ?? []))} /></label></div>
          {byModel && <div><label>{T.model} <input value={model} onChange={(event) => { setModel(event.target.value); clearPreview(); }} /></label></div>}
          {needsRecord && <div><label>{T.record} <input value={record} inputMode="numeric" onChange={(event) => { setRecord(event.target.value); clearPreview(); }} /></label></div>}
          {needsDate && <div><label>{T.approved} <input type="date" value={approved} onChange={(event) => { setApproved(event.target.value); clearPreview(); }} /></label></div>}
          <Button small disabled={!ready || busy} onClick={() => void submit(false)}>{T.preview}</Button>
          {plan && <div>
            <p>{T.target}: {files.length}개{byModel && model.trim() ? ` · ${T.model} ${model.trim()}` : ""}{needsRecord && record.trim() ? ` · ${T.record} ${record.trim()}` : ""}</p>
            <ul aria-label={T.paths}>{plan.paths.map((path) => <li key={path}>{path}</li>)}</ul>
            <Button small disabled={busy} onClick={() => void submit(true)}>{T.save}</Button>
          </div>}
          <div role="status">{busy ? T.busy : message}</div>
        </fieldset>
      )}
    </div>
  );
}

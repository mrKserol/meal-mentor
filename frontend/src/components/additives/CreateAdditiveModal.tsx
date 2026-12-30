import axios from "axios";
import { type ChangeEvent, useEffect, useRef, useState } from "react";
import { Camera, ImagePlus, Pencil } from "lucide-react";
import { analyzeAdditiveImageBase64, createAdditive, getAdditiveNutrientFields, updateAdditive } from "../../api/additivesApi";
import { tokenSubject } from "../../api/sessionTokens";
import type { AdditiveItem, AdditiveAnalyzeResponse, NutrientField } from "../../types/additives";
import { fileToBase64 } from "../../utils/mealFlow";
import { AdditiveAccess } from "./AdditiveAccess";
import { PrivatePhoto } from "../PrivatePhoto";
import { Button, Field, LoadingState } from "../ui";
import { Dialog } from "../ui/Dialog";
import { AdditiveNutrientsForm } from "./AdditiveNutrientsForm";
import { nutrientInputs, nutrientValues } from "./additiveValues";

type Props = {
  open: boolean;
  accessToken: string;
  additive?: AdditiveItem;
  readOnly?: boolean;
  onClose: () => void;
  onSaved: () => void;
};

export function CreateAdditiveModal(props: Props) {
  return props.open ? <Editor key={tokenSubject(props.accessToken) + ":" + props.additive?.id} {...props}/> : null;
}

function Editor({ accessToken, additive, onClose, onSaved, readOnly }: Props) {
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  const [phase, setPhase] = useState<"intro" | "analysis" | "form" | "saving">(additive ? "form" : "intro");
  const [error, setError] = useState("");
  const [mime, setMime] = useState("image/jpeg");
  const [photo, setPhoto] = useState<string>();
  const [restricted, setRestricted] = useState(false);
  const [retry, setRetry] = useState(false);
  const [name, setName] = useState(additive?.additive_name ?? "");
  const [label, setLabel] = useState(additive?.serving_label ?? "");
  const [grams, setGrams] = useState(String(additive?.serving_size_g ?? ""));
  const [values, setValues] = useState(() => nutrientInputs(additive?.nutrients ?? {}));
  const [ignored, setIgnored] = useState<AdditiveAnalyzeResponse["ignored"]>([]);
  const [fields, setFields] = useState<NutrientField[]>();
  const [attempt, setAttempt] = useState(0);
  const busy = phase === "analysis" || phase === "saving";
  useEffect(() => {
    let live = true;
    getAdditiveNutrientFields(accessToken).then(data => { if (live) setFields(data); })
      .catch(() => { if (live) setFields([]); });
    return () => { live = false; };
  }, [accessToken, attempt]);

  async function analyze(image: string) {
    setPhase("analysis");
    setError("");
    setRetry(false);
    try {
      const result = await analyzeAdditiveImageBase64(accessToken, image);
      if (result.status !== "success") {
        setError(result.error || "Этикетка не распознана. Введите состав вручную.");
        return;
      }
      setLabel(result.serving_label ?? "");
      setGrams(String(result.serving_size_g ?? ""));
      setValues(nutrientInputs(result.nutrients ?? {}));
      setIgnored(result.ignored ?? []);
    } catch (e) {
      const denied = axios.isAxiosError(e) && [403,429].includes(e.response?.status ?? 0);
      setRestricted(denied);
      setRetry(!denied);
      const detail = axios.isAxiosError(e) && e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Не удалось получить состав. Повторите запрос или заполните вручную.");
    } finally { setPhase("form"); }
  }

  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || busy) return;
    setPhase("analysis");
    try {
      const image = await fileToBase64(file);
      setMime(file.type || "image/jpeg");
      setPhoto(image);
      await analyze(image);
    } catch {
      setError("Не удалось открыть фото. Выберите другой файл.");
      setPhase("intro");
    }
  }

  async function save() {
    if (!name.trim() || busy || readOnly) return;
    setRetry(false);
    setPhase("saving");
    setError("");
    try {
      const payload = { additive_name: name.trim(), serving_label: label.trim() || null,
        serving_size_g: grams === "" ? null : Number(grams), nutrients: nutrientValues(values) };
      if (additive) await updateAdditive(accessToken, additive.id, payload);
      else await createAdditive(accessToken, {...payload, image_base64: photo ?? null});
      onSaved();
      onClose();
    } catch (e) {
      setRestricted(axios.isAxiosError(e) && e.response?.status === 403);
      setPhase("form");
      setError("Не удалось подтвердить сохранение. Проверьте данные и соединение.");
    }
  }

  const src = additive?.photo_large_url || additive?.photo_thumb_url;
  return <Dialog open busy={busy} onClose={onClose} className="mm-supp"
    title={readOnly ? "Состав добавки" : additive ? "Изменить добавку" : "Создать добавку"}>
    <input type="file" hidden ref={camera} accept="image/*" capture="environment" onChange={choose}/>
    <input type="file" hidden ref={gallery} accept="image/*" onChange={choose}/>
    {error && phase !== "form" && <p role="alert">{error}</p>}
    {phase === "intro" ? <div className="space-y-3">
      <p>Сфотографируйте этикетку так, чтобы были видны размер порции и состав.</p>
      <Button className="w-full" onClick={() => camera.current?.click()}><Camera size={20}/>Сфотографировать</Button>
      <Button className="w-full" variant="soft" onClick={() => gallery.current?.click()}><ImagePlus size={20}/>Загрузить фото</Button>
      <Button className="w-full" variant="quiet" onClick={() => {setError(""); setPhase("form");}}><Pencil size={18}/>Ввести вручную</Button>
    </div> : phase === "analysis" ? <LoadingState title="Распознаём этикетку…"/> :
    <form onSubmit={e => {e.preventDefault(); void save();}}>
      {src && <PrivatePhoto src={src} alt="Этикетка" className="mx-auto max-h-80 rounded-xl object-contain"/>}
      {photo && <img src={"data:" + mime + ";base64," + photo} alt="Этикетка" className="mx-auto max-h-48 rounded-xl object-contain"/>}
      {restricted && <AdditiveAccess/>}
      {(retry || restricted) && error && <p role="alert">{error}</p>}
      {retry && photo && !label && !grams && !Object.keys(values).length && <Button variant="soft" disabled={busy} onClick={() => void analyze(photo)}>Повторить распознавание</Button>}
      <fieldset disabled={busy || readOnly} className="min-w-0 space-y-4">
        <Field maxLength={255} label="Название добавки" value={name} onChange={e => setName(e.target.value)} required/>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Порция" placeholder="Например, 1 капсула" value={label} onChange={e => setLabel(e.target.value)}/>
          <Field label="Вес порции, г" type="number" min="0" step="any" inputMode="decimal" value={grams} onChange={e => setGrams(e.target.value)}/>
        </div>
        {!fields ? <LoadingState/> : fields.length > 0 &&
          <AdditiveNutrientsForm readOnly={readOnly} nutrientFields={fields} nutrients={values} onChange={setValues}/>}
        {ignored.length > 0 && <div className="text-sm"><strong>Не учтено при распознавании</strong>
          {ignored.map((item,i) => <p key={i}>{item.label} {item.amount}</p>)}</div>}
      </fieldset>
      {fields?.length === 0 && <Button variant="soft" onClick={() => setAttempt(n => n+1)}>Загрузить нутриенты повторно</Button>}
      {!readOnly && <Button type="submit" className="w-full" busy={busy} disabled={!name.trim() || !fields?.length}>Сохранить</Button>}
    </form>}
    {phase === "form" && !retry && !restricted && error && <p role="alert">{error}</p>}
  </Dialog>;
}

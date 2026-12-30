import { Minus, Plus } from "lucide-react";
import { useState } from "react";
import type { NutrientField } from "../../types/additives";
import { Button, Field, IconButton, Select } from "../ui";

type Props = {
  readOnly?: boolean;
  nutrients: Record<string, string>;
  nutrientFields: NutrientField[];
  onChange: (values: Record<string, string>) => void;
};

export function AdditiveNutrientsForm({ nutrients, nutrientFields, onChange, readOnly }: Props) {
  const [adding, setAdding] = useState(false);
  const fields = nutrientFields.filter(f => f.key !== "fatty_acids_total_trans_mg");
  if (readOnly) return <dl>
    {fields.filter(f => f.key in nutrients).map(f =>
      <div key={f.key} className="flex flex-wrap justify-between gap-2 py-2">
        <dt>{f.label}</dt><dd>{nutrients[f.key]} {f.unit}</dd>
      </div>)}
  </dl>;
  const available = fields.filter(f => !(f.key in nutrients));
  return <section className="space-y-3">
    <h3 className="font-bold">Состав на порцию</h3>
    {fields.filter(f => f.key in nutrients).map(({key, label, unit}) =>
      <div key={key} className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <Field label={unit ? label + ", " + unit : label} type="number" step="any" min="0"
            inputMode="decimal" required value={nutrients[key]}
            onChange={e => onChange({...nutrients, [key]: e.target.value})} />
        </div>
        <IconButton label={"Удалить " + label} onClick={() => {
          const next = {...nutrients};
          delete next[key];
          onChange(next);
        }}><Minus size={18}/></IconButton>
      </div>)}
    {available.length > 0 && (adding ?
      <Select label="Нутриент" value="" autoFocus onChange={e => {
        if (e.target.value) onChange({...nutrients, [e.target.value]: ""});
        setAdding(false);
      }}>
        <option value="">Выберите нутриент</option>
        {available.map(f => <option key={f.key} value={f.key}>{f.label} ({f.unit})</option>)}
      </Select> :
      <Button variant="soft" onClick={() => setAdding(true)}><Plus size={18}/>Добавить нутриент</Button>)}
  </section>;
}

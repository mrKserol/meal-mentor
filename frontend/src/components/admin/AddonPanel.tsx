import { useEffect, useState } from "react";
import axios from "axios";
import { authClient } from "../../api/authApi";
import { upsertPlanFeature, type AdminPlan } from "../../api/adminApi";
import { optionStatus, type Option } from "../../utils/addons";

interface CatalogItem {
  code: string;
  display_name: string;
  price_kopecks: number | null;
  period_days: number | null;
  period_months: number | null;
  is_active: boolean;
  features: { daily_ai_chat_messages_limit?: number };
}
interface Access {
  options: Option[];
  history: { id: number; code: string; starts_at: string; ends_at: string; status: string }[];
  events: { operation_id: string; actor_id: number | null; action: string; created_at: string }[];
}
const field = "w-full rounded-xl border border-slate-200 px-3 py-2 text-sm";
const button = "rounded-xl bg-green-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50";
const auth = (token: string) => ({ headers: { Authorization: `Bearer ${token}` } });
type Props = { token: string; changed: () => Promise<void> };

export function Catalog({token, plans, changed}: Props & {plans: AdminPlan[]}) {
  const [rows, setRows] = useState<CatalogItem[]>([]);
  const [error,setError] = useState("");
  useEffect(() => {
    void authClient.get("/admin/addons",auth(token)).then(r => setRows(r.data)).catch(() => setError("Не удалось загрузить каталог"));
  }, [token]);
  return <section className="space-y-3">
    <p>Ручная выдача находится в карточке пользователя. Пустая цена означает, что продажа недоступна. Оплата не подключена.</p>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    <div className="grid gap-4 md:grid-cols-3">{rows.map(item =>
      <form key={item.code} className="space-y-3 rounded-2xl bg-white p-4 text-sm" onSubmit={async e => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const value = (key: string) => form.get(key) ? Number(form.get(key)) : null;
        setError("");
        try {
          const {data} = await authClient.patch("/admin/addons/"+item.code,{
            display_name: form.get("title"), is_active: form.has("active"), price_kopecks:value("price"),
            ...(!item.period_months && {period_days:value("period")}),
            ...(item.code==="ai_chat" && form.get("limit") && {chat_limit:value("limit")}),
          },auth(token));
          setRows(old => old.map(row => row.code===item.code ? data : row));
          setError("Настройки сохранены");
        } catch { setError("Не удалось сохранить настройки"); }
      }}>
        <h3 className="text-lg font-bold">{item.display_name}</h3>
        <label className="block">Название<input name="title" required defaultValue={item.display_name} className={field}/></label>
        <label className="block">Цена в копейках<input name="price" type="number" min="0" placeholder="Не задана" defaultValue={item.price_kopecks ?? ""} className={field}/></label>
        {item.period_months ? <p>Период – календарный месяц</p> :
          <label className="block">Период в днях<input name="period" type="number" min="1" defaultValue={item.period_days ?? ""} className={field}/></label>}
        {item.code==="ai_chat" && <label className="block">Сообщений в день для отдельной опции<input name="limit" type="number" min="-1" defaultValue={item.features.daily_ai_chat_messages_limit} className={field}/></label>}
        <label className="block"><input name="active" type="checkbox" defaultChecked={item.is_active}/> Доступна для выдачи</label>
        <button className={button}>Сохранить</button>
        {item.code!=="curator" && <fieldset className="space-y-2 border-t pt-2">
          <legend>Включено в тариф</legend>
          {plans.filter(plan => plan.code!=="free").map(plan => {
            const key=item.code+"_enabled";
            const checked=plan.features.find(f=>f.feature_key===key)?.value_bool ?? false;
            return <label key={plan.id} className="block"><input type="checkbox" checked={checked}
              onChange={async e => {
                const value_bool=e.target.checked;
                if (!window.confirm(`Изменить доступ «${item.display_name}» для всех пользователей тарифа «${plan.name}»?`)) return;
                try {
                  await upsertPlanFeature(token,plan.id,key,{feature_key:key,feature_name:item.display_name,value_type:"boolean",value_bool});
                  await changed();
                } catch { setError("Не удалось изменить тариф"); }
              }}/> {plan.name}</label>;
          })}
        </fieldset>}
      </form>)}</div>
  </section>;
}

export function UserOptions({token,uid,changed}: Props & {uid:number}) {
  const [data,setData] = useState<Access>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const base="/admin/users/"+uid;
  useEffect(() => {
    let current=true;
    void authClient.get<Access>(base+"/addons",auth(token)).then(r=>{if(current)setData(r.data);})
      .catch(()=>setError("Не удалось загрузить опции"));
    return ()=>{current=false;};
  }, [base,token]);
  async function action(path:string,body?:object) {
    setBusy(true);setError("");
    try {
      if (body) await authClient.post(path,{...body,operation_id:crypto.randomUUID()},auth(token));
      else await authClient.delete(path,auth(token));
      setData((await authClient.get<Access>(base+"/addons",auth(token))).data);
      await changed();
    } catch (e) {
      const detail=axios.isAxiosError(e) && e.response?.data?.detail;
      setError(typeof detail==="string"?detail:"Не удалось изменить доступ");
    } finally {setBusy(false);}
  }
  return <section className="space-y-3 rounded-2xl bg-slate-50 p-3 text-sm">
    <h3 className="font-bold">Опции пользователя</h3>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    {data?.options.map(item=><div key={item.code} className="space-y-2 rounded-xl bg-white p-3">
      <strong>{item.display_name}</strong><p>{optionStatus(item)}</p>
      {item.source==="manual" && <button className="text-green-700" disabled={busy}
        onClick={()=>void action(base+"/feature-overrides/"+item.code+"_enabled")}>Снять ручное переопределение</button>}
      {item.grant_id && <>
        {(item.included || item.source==="manual") && <p>Отдельный срок до {new Date(item.ends_at!).toLocaleString("ru-RU")}</p>}
        <button disabled={busy} className="text-red-700" onClick={()=>{
          if(window.confirm(`Отозвать отдельную опцию «${item.display_name}» для ID ${uid}? Права тарифа и ручные настройки сохранятся.`))
            void action("/admin/addon-grants/"+item.grant_id+"/revoke",{});
        }}>Отозвать опцию</button>
      </>}
      {!item.grant_id && !item.included && item.eligible && item.source!=="manual" &&
        <form className="flex gap-2" onSubmit={e=>{
          e.preventDefault();
          const days=Number(new FormData(e.currentTarget).get("days"));
          if(window.confirm(`Выдать «${item.display_name}» для ID ${uid} на ${days} дн. без оплаты?`))
            void action(base+"/addons",{code:item.code,days});
        }}>
          <input required name="days" type="number" min="1" placeholder="Дней" aria-label={"Дней – "+item.display_name} className={field}/>
          <button className={button} disabled={busy}>Выдать</button>
        </form>}
    </div>)}
    {data && <details><summary>История доступа</summary>
      {data.history.map(h=><p key={h.id}>{h.code} · {h.status} · {new Date(h.starts_at+"Z").toLocaleDateString()} – {new Date(h.ends_at+"Z").toLocaleDateString()}</p>)}
      {data.events.map(e=><p key={e.operation_id}>{new Date(e.created_at+"Z").toLocaleString()} · {e.action} · ID {e.actor_id}</p>)}
    </details>}
  </section>;
}

import React, { useEffect, useState } from 'react';
import { ShieldAlert, BarChart3, Users, Settings, Terminal, Save } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import type { DietType, UserProfile } from '../types';
import { api } from '../services/api';

export const SettingsView: React.FC<{
  profile: UserProfile;
  onProfileUpdated: (p: UserProfile) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}> = ({ profile, onProfileUpdated, onToast }) => {
  const [name, setName] = useState(profile.name);
  const [city, setCity] = useState(profile.city);
  const [address, setAddress] = useState(profile.address);
  const [diet, setDiet] = useState<DietType>(profile.diet);
  const [allergens, setAllergens] = useState(profile.allergens.join(', '));
  const [budget, setBudget] = useState(profile.default_budget);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const updated = await api.updateProfile({
        name,
        city,
        address,
        diet,
        allergens: allergens.split(',').map((s) => s.trim()).filter(Boolean),
        default_budget: Number(budget),
      });
      onProfileUpdated(updated);
      onToast('Profile & safety preferences saved!', 'success');
    } catch (err: unknown) {
      onToast(err instanceof Error ? err.message : 'Failed to save profile', 'error');
    }
  };

  return (
    <form onSubmit={handleSave} className="max-w-xl bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-4">
      <h2 className="text-lg font-bold flex items-center gap-2">
        <Settings className="w-5 h-5 text-orange-600" /> Preference Control Center
      </h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
        <div>
          <label className="block text-xs font-medium text-stone-500 mb-1">Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
        </div>
        <div>
          <label className="block text-xs font-medium text-stone-500 mb-1">City</label>
          <select value={city} onChange={(e) => setCity(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800">
            {['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'].map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-stone-500 mb-1">Dietary Preference</label>
          <select value={diet} onChange={(e) => setDiet(e.target.value as DietType)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800">
            <option value="veg">Vegetarian (veg)</option>
            <option value="jain">Jain (jain)</option>
            <option value="eggetarian">Eggetarian (eggetarian)</option>
            <option value="nonveg">Non-Vegetarian (nonveg)</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-stone-500 mb-1">Default Budget (₹)</label>
          <input type="number" min={50} value={budget} onChange={(e) => setBudget(Number(e.target.value))} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
        </div>
      </div>
      <div className="text-sm">
        <label className="block text-xs font-medium text-stone-500 mb-1">Allergens (comma-separated, e.g. peanut, shellfish, dairy)</label>
        <input value={allergens} onChange={(e) => setAllergens(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
      </div>
      <div className="text-sm">
        <label className="block text-xs font-medium text-stone-500 mb-1">Delivery Address</label>
        <input value={address} onChange={(e) => setAddress(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
      </div>
      <button type="submit" className="px-5 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-sm font-semibold flex items-center gap-2 cursor-pointer">
        <Save className="w-4 h-4" /> Save Preferences
      </button>
    </form>
  );
};

export const GroupOrderView: React.FC<{
  onTransfer: (cart:import("../types").Cart)=>void;
  profile: UserProfile;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}> = ({ profile, onToast, onTransfer }) => {
  const [cap,setCap] = useState(1200);
  const [group, setGroup] = useState<Record<string, unknown> | null>(null);
  const [inviteInput, setInviteInput] = useState(location.hash.split('#group=')[1] || '');
  const [dishId, setDishId] = useState('');

  const handleCreate = async () => {
    try {
      const g = await api.createGroup(profile.city, cap);
      const details = await api.getGroup(g.id);
      setGroup(details);
      onToast(`Group ${g.id} created!`, 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to create group', 'error');
    }
  };

  const handleJoin = async () => {
    if (!inviteInput.trim()) return;
    try {
      const g = await api.joinGroup(inviteInput.trim().split('#group=').pop()!);
      setGroup(await api.getGroup(g.id));
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to join group', 'error');
    }
  };

  const handleAdd = async () => {
    if (!group || !dishId.trim()) return;
    try {
      const updated = await api.addGroupItem(String(group.id), dishId.trim(), 1);
      setGroup(updated);
      setDishId('');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Dish blocked or invalid', 'error');
    }
  };

  return (
    <div className="bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-5 max-w-2xl">
      <h2 className="text-lg font-bold flex items-center gap-2">
        <Users className="w-5 h-5 text-orange-600" /> Group Ordering &amp; Budget Splitting
      </h2>
      <div className="flex flex-wrap gap-3">
        <label>Group budget ₹ <input className="border rounded p-2 w-24" type="number" min={100} max={50000} value={cap} onChange={e=>setCap(Number(e.target.value))}/></label>
        <button onClick={handleCreate} className="px-4 py-2 rounded-xl bg-orange-600 text-white text-sm font-semibold cursor-pointer">
          Create New Group Order
        </button>
        <div className="flex gap-2">
          <input
            value={inviteInput}
            onChange={(e) => setInviteInput(e.target.value)}
            placeholder="Paste invite token..."
            className="px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800 text-sm"
          />
          <button onClick={handleJoin} className="px-4 py-2 rounded-xl border border-stone-300 dark:border-stone-700 text-sm font-medium cursor-pointer">
            Join
          </button>
        </div>
      </div>
      {group && (
        <div className="p-4 rounded-xl bg-stone-50 dark:bg-stone-800/50 space-y-3 text-sm">
          <div className="flex justify-between">
            <span><strong>Group:</strong> {String(group.id)} ({String(group.city)})</span>
            <span className="font-mono text-xs bg-white dark:bg-stone-900 px-2 py-1 rounded border">
              Invite: {String(group.invite_token)}
            </span>
          </div>
          <button className="font-semibold text-orange-600" onClick={async () => {
            try { await navigator.clipboard.writeText(location.origin + location.pathname + '#group=' + group.invite_token); onToast('Invite link copied','success'); }
            catch { onToast('Copy the invite code instead','error'); }
          }}>Copy invite link</button>
          <button className="ml-4" onClick={() => api.getGroup(String(group.id)).then(setGroup).catch(()=>onToast('Unable to refresh','error'))}>Refresh group</button>
          <p>Use dishes from one restaurant. The owner reviews the combined cart before ordering.</p>
          {(group.items as {dish_name:string;quantity:number;added_by:string}[]).map((i,k)=><p key={k}>{i.quantity} × {i.dish_name} · {i.added_by}</p>)}
          {Boolean(group.is_owner) && group.status==="OPEN" && <button className="bg-orange-600 text-white rounded-xl p-2" onClick={async()=>{
             try {
               const cart=await api.transferGroup(String(group.id));
               setGroup({...group,status:"TRANSFERRED"}); onTransfer(cart);
             } catch(e){onToast(e instanceof Error?e.message:"Transfer failed","error")}
          }}>Close group & review in cart</button>}
          {group.status!=="OPEN" && <p>Closed · moved to owner cart</p>}
          <div>{Object.entries(group.item_based_split as Record<string,number>).map(([who,total]) => <p key={who}>{who} · ₹{total}</p>)}</div>
          <div>
            <strong>Total:</strong> ₹{String(group.total_amount)} • <strong>Members:</strong> {String(group.member_count)} • <strong>Equal Split:</strong> ₹{String(group.equal_split_per_person)}/person
          </div>
          <div className="flex gap-2">
            <input
              value={dishId}
              onChange={(e) => setDishId(e.target.value)}
              placeholder="Add Dish ID (e.g. D0001)"
              className="px-3 py-1.5 rounded-lg border border-stone-200 dark:border-stone-700 bg-white dark:bg-stone-900 text-xs"
            />
            <button onClick={handleAdd} className="px-3 py-1.5 rounded-lg bg-orange-600 text-white text-xs font-semibold cursor-pointer">
              Add Safe Dish
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export const EvalAndSecurityDashboard: React.FC = () => {
  const [runs, setRuns] = useState<Record<string, unknown>[]>([]);
  const [events, setEvents] = useState<{ id: number; event_type: string; severity: string; details: Record<string, unknown>; created_at: string }[]>([]);

  useEffect(() => {
    api.getEvaluationResults().then(setRuns).catch(() => {});
    api.getSecurityEvents().then(setEvents).catch(() => {});
  }, []);

  const latest = runs[0];
  const chartData = latest
    ? [
        { name: 'Passed', value: Number(latest.passed || 0) },
        { name: 'Failed', value: Number(latest.failed || 0) },
        { name: 'Violations', value: Number(latest.constraint_violations || 0) },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-4">
        <h2 className="text-lg font-bold flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-orange-600" /> AI Evaluation Dashboard
        </h2>
        {latest ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 items-center">
            <div className="space-y-2 text-sm">
              <div><strong>Model:</strong> {String(latest.model_name)}</div>
              <div><strong>Intents Evaluated:</strong> {String(latest.total_intents)}</div>
              <div><strong>Passed / Failed:</strong> {String(latest.passed)} / {String(latest.failed)}</div>
              <div><strong>Constraint Violations:</strong> {String(latest.constraint_violations)}</div>
              <div><strong>Avg Tool Calls:</strong> {String(latest.avg_tool_calls)} | <strong>Avg Latency:</strong> {String(latest.avg_latency_ms)} ms</div>
              <div>Estimated USD {String(latest.estimated_cost_usd ?? "unavailable")}</div>
              <div><strong>Total Tokens:</strong> {String(latest.total_tokens)}</div>
            </div>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <XAxis dataKey="name" />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#ea580c" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        ) : (
          <p className="text-sm text-stone-500">
            No evaluation runs recorded yet. Run <code className="bg-stone-100 dark:bg-stone-800 px-1.5 py-0.5 rounded">python evaluations/run_evals.py</code> with a valid <code className="bg-stone-100 dark:bg-stone-800 px-1.5 py-0.5 rounded">GEMINI_API_KEY</code> to populate genuine results.
          </p>
        )}
      </div>

      <div className="bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-4">
        <h2 className="text-lg font-bold flex items-center gap-2">
          <ShieldAlert className="w-5 h-5 text-orange-600" /> AI Security &amp; Guardrail Monitor
        </h2>
        {events.length === 0 ? (
          <p className="text-sm text-stone-500">No guardrail block or injection events logged for your session yet.</p>
        ) : (
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {events.map((ev) => (
              <div key={ev.id} className="p-3 rounded-xl bg-stone-50 dark:bg-stone-800/60 text-xs flex justify-between items-center">
                <div>
                  <span className="font-semibold text-orange-700 dark:text-orange-400">{ev.event_type}</span>{' '}
                  <span className="text-stone-500">({ev.severity})</span>
                  <div className="font-mono text-[11px] text-stone-600 dark:text-stone-400 mt-0.5">
                    {JSON.stringify(ev.details)}
                  </div>
                </div>
                <span className="text-stone-400">{new Date(ev.created_at).toLocaleTimeString()}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export const MCPGuideView: React.FC = () => (
  <div className="bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-4 max-w-3xl text-sm">
    <h2 className="text-lg font-bold flex items-center gap-2">
      <Terminal className="w-5 h-5 text-orange-600" /> Remote MCP Server Integration Guide
    </h2>
    <p className="text-stone-600 dark:text-stone-300">
      Connect any Streamable HTTP MCP client (MCP Inspector, Cursor, Claude) to <code className="bg-stone-100 dark:bg-stone-800 px-1.5 py-0.5 rounded">/mcp</code> using a per-user Bearer token.
    </p>
    <div className="p-4 rounded-xl bg-stone-950 text-stone-100 font-mono text-xs overflow-x-auto space-y-2">
      <div># 1. Generate an isolated evaluator token:</div>
      <div>curl -X POST http://localhost:8000/api/eval/token \</div>
      <div>  -H "Content-Type: application/json" \</div>
      <div>  -d '{"{\"diet\":\"veg\",\"allergens\":[\"peanut\"],\"city\":\"Chennai\",\"budget\":500}"}'</div>
      <div className="pt-2"># 2. Connect MCP client to http://localhost:8000/mcp with:</div>
      <div>Authorization: Bearer &lt;token&gt;</div>
    </div>
    <div className="text-xs text-stone-500">
      Available mandatory tools: <code>search_restaurants</code>, <code>get_menu</code>, <code>add_to_cart</code>, <code>view_cart</code>, <code>preview_order</code>, <code>place_order</code>, <code>track_order</code>, <code>cancel_order</code>.
    </div>
  </div>
);

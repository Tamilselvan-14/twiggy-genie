import { useState } from 'react';
import type { Cart, CartItem, Dish } from '../types';
import { api } from '../services/api';

type Props = { cart: Cart; line: CartItem; busy: boolean; swap: (id:string)=>void };

export function DishSwap({cart,line,busy,swap}:Props) {
  const [options,setOptions] = useState<Dish[]|null>(null);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState('');
  async function toggle() {
    if (options) {setOptions(null); return;}
    setLoading(true);
    setError('');
    try {
      const menu = await api.getMenu(line.restaurant_id,false);
      setOptions(menu.dishes.filter(d=>d.is_compatible &&
        !cart.items.some(i=>i.dish_id===d.id) &&
        cart.total-line.line_total+d.price*line.quantity<=cart.budget));
    } catch {setError('Cannot load replacements. Try again.');}
    finally {setLoading(false);}
  }
  const pool = options || [];
  const picks = [
    {label:'Lowest price',dish:pool.filter(d=>d.price<line.unit_price).sort((a,b)=>a.price-b.price)[0]},
    {label:'Milder',dish:pool.filter(d=>d.spice_level<line.spice_level).sort((a,b)=>a.spice_level-b.spice_level || b.rating-a.rating)[0]},
    {label:'Top rated',dish:[...pool].sort((a,b)=>b.rating-a.rating)[0]}
  ].filter((p,i,all)=>p.dish && all.findIndex(x=>x.dish?.id===p.dish.id)===i);
  return <section className="mt-2 border-t border-stone-200 dark:border-stone-700 pt-2 text-xs">
    <button type="button" aria-expanded={!!options} disabled={loading||busy} onClick={toggle}
      className="font-semibold text-orange-700 dark:text-orange-300 cursor-pointer">
      {loading?'Checking menu…':options?'Close alternatives':'Compare alternatives'}
    </button>
    {error && <p role="alert">{error}</p>}
    {options && <div className="mt-2 space-y-2">
      {!picks.length && <p>No other matching dish fits your budget at this restaurant.</p>}
      {picks.map(({label,dish})=>{
        const diff=(dish.price-line.unit_price)*line.quantity;
        return <div key={dish.id} className="rounded-xl bg-white dark:bg-stone-900 p-3 space-y-1">
          <div className="flex justify-between gap-2 font-semibold">
            <span>{label}</span><span>{diff<0?'Save ₹'+(-diff):diff>0?'+₹'+diff:'Same price'}</span>
          </div>
          <p>{line.quantity} × {dish.name} · Spice {dish.spice_level}/5 · ★ {dish.rating}</p>
          <p>Listed allergens: {dish.allergens.join(', ') || 'none listed'}</p>
          <button type="button" disabled={busy} onClick={()=>swap(dish.id)}
            className="mt-1 font-bold text-orange-700 dark:text-orange-300 cursor-pointer">
            Swap · New total ₹{cart.total+diff}
          </button>
        </div>
      })}
    </div>}
  </section>;
}

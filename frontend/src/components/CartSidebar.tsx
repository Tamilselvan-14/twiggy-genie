import { DishSwap } from './DishSwap';
import React, { useState } from 'react';
import { ShoppingBag, Trash2, Plus, Minus, ShieldCheck, AlertTriangle, Clock, CheckCircle2 } from 'lucide-react';
import type { Cart, Order, OrderPreview } from '../types';
import { api } from '../services/api';
import { getDishImage } from '../utils/foodImages';

interface CartSidebarProps {
  cart: Cart | null;
  onCartUpdated: (cart: Cart) => void;
  onOrderPlaced: (order: Order) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}

export const CartSidebar: React.FC<CartSidebarProps> = ({
  cart,
  onCartUpdated,
  onOrderPlaced,
  onToast,
}) => {
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [highValueConfirmed, setHighValueConfirmed] = useState(false);
  React.useEffect(()=>{setPreview(null);setHighValueConfirmed(false)},[cart?.cart_version]);
  const [loading, setLoading] = useState(false);

  const [now,setNow] = useState(Date.now());
  React.useEffect(()=>{
    if (!preview) return;
    setNow(Date.now());
    const timer = window.setInterval(()=>setNow(Date.now()),1000);
    return ()=>window.clearInterval(timer);
  },[preview]);
  const remaining = preview ? Math.max(0, Math.ceil((Date.parse(preview.expires_at)-now)/1000)) : 0;

  async function swap(line:number, dish:string) {
    if (!cart || loading) return;
    setLoading(true);
    try {
      onCartUpdated(await api.swapCartItem(line,dish,cart.cart_version));
      onToast('Dish replaced. Review the updated total.');
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Could not replace dish','error');
      try {onCartUpdated(await api.getCart());} catch { /* keep current display */ }
    } finally {setLoading(false);}
  }

  const handleQty = async (itemId: number, qty: number) => {
    setLoading(true);
    try {
      const updated = await api.updateCartItem(itemId, qty);
      onCartUpdated(updated);
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to update cart', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleClear = async () => {
    setLoading(true);
    try {
      const updated = await api.clearCart();
      onCartUpdated(updated);
      setPreview(null);
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to clear cart', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handlePreview = async () => {
    setLoading(true);
    setHighValueConfirmed(false);
    try {
      const p = await api.previewOrder();
      setPreview(p);
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Preview failed', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!preview) return;
    setLoading(true);
    try {
      if (preview.requires_high_value_confirm && !highValueConfirmed) {
        try {
          await api.placeOrder(preview.confirmation_id, false);
        } catch (err) {
          if (!(err instanceof Error && err.message.includes("second confirmation"))) throw err;
          setHighValueConfirmed(true);
          return;
        }
        throw Error("Unexpected order state. Check Orders.");
      }
      const order = await api.placeOrder(preview.confirmation_id, highValueConfirmed);
      setPreview(null);
      const freshCart = await api.getCart();
      onCartUpdated(freshCart);
      onOrderPlaced(order);
      onToast(`Order ${order.id} placed successfully!`, 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to place order', 'error');
    } finally {
      setLoading(false);
    }
  };

  const budgetPct = cart && cart.budget > 0 ? Math.min(100, Math.round((cart.total / cart.budget) * 100)) : 0;

  return (
    <aside className="flex flex-col h-full bg-white dark:bg-stone-900 border-l border-stone-200 dark:border-stone-800 w-full">
      <div className="p-4 border-b border-stone-200 dark:border-stone-800 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ShoppingBag className="w-5 h-5 text-orange-600" />
          <h2 className="font-semibold text-stone-900 dark:text-stone-100">Live Cart</h2>
        </div>
        {cart && (
          <button
            onClick={handleClear}
            disabled={loading}
            className="text-xs text-stone-500 hover:text-red-600 flex items-center gap-1 cursor-pointer"
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear & reset limits
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {!cart || cart.items.length === 0 ? (
          <div className="text-center py-12 text-stone-500 dark:text-stone-400 text-sm">
            <ShoppingBag className="w-10 h-10 mx-auto mb-2 text-stone-300 dark:text-stone-700" />
            Your cart is empty. Ask Genie or browse restaurants to add safe dishes.
          </div>
        ) : (
          <>
            <div className="text-xs font-medium text-orange-700 dark:text-orange-400 bg-orange-50 dark:bg-orange-950/40 px-3 py-2 rounded-lg flex items-center justify-between">
              <span>{cart.restaurant_name}</span>
              {cart.eta_minutes && (
                <span className="flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5" /> ~{cart.eta_minutes}m
                </span>
              )}
            </div>

            {!cart.all_items_valid && <div role="alert" className="rounded-xl p-3 text-xs bg-amber-100 text-amber-950">
              <strong>Review your cart</strong>
              {cart.validation_errors.map((msg,i)=><p key={i}>{msg}</p>)}
            </div>}
            {cart.items.map((item) => (
              <div
                key={item.id}
                className="p-3 rounded-2xl border border-stone-200 dark:border-stone-800 bg-stone-50/70 dark:bg-stone-800/40"
              >
                <div className="flex items-start gap-3">
                  <img
                    src={getDishImage(item.dish_name)}
                    alt={`${item.dish_name} thumbnail`}
                    className="w-12 h-12 rounded-xl object-cover shrink-0"
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex justify-between items-start gap-2">
                      <div className="font-semibold text-sm text-stone-900 dark:text-stone-100 truncate">
                        {item.dish_name}
                      </div>
                      <div className="font-bold text-sm text-stone-900 dark:text-stone-100 shrink-0">
                        ₹{item.line_total}
                      </div>
                    </div>
                    <div className="text-xs text-stone-500 mt-0.5">
                      ₹{item.unit_price} each • {item.veg_type.toUpperCase()}
                      {item.jain_friendly ? ' • Jain' : ''}
                    </div>
                  </div>
                </div>
                <div className="flex items-center justify-between mt-2.5">
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => handleQty(item.id, item.quantity - 1)}
                      disabled={loading}
                      className="w-6 h-6 rounded-md border border-stone-300 dark:border-stone-700 flex items-center justify-center hover:bg-stone-200 dark:hover:bg-stone-700 cursor-pointer"
                    >
                      <Minus className="w-3 h-3" />
                    </button>
                    <span className="text-sm font-medium w-6 text-center">{item.quantity}</span>
                    <button
                      onClick={() => handleQty(item.id, item.quantity + 1)}
                      disabled={loading}
                      className="w-6 h-6 rounded-md border border-stone-300 dark:border-stone-700 flex items-center justify-center hover:bg-stone-200 dark:hover:bg-stone-700 cursor-pointer"
                    >
                      <Plus className="w-3 h-3" />
                    </button>
                  </div>
                  {cart.all_items_valid && <span className="text-xs text-emerald-700 dark:text-emerald-400 flex items-center gap-1">
                    <ShieldCheck className="w-3.5 h-3.5" /> Matches filters
                  </span>}
                </div>
                <DishSwap key={cart.cart_version} cart={cart} line={item} busy={loading} swap={id=>swap(item.id,id)} />
              </div>
            ))}
          </>
        )}
      </div>

      {cart && (
        <div className="p-4 border-t border-stone-200 dark:border-stone-800 space-y-3 bg-stone-50 dark:bg-stone-950/50">
          <div>
            <div className="flex justify-between text-xs text-stone-600 dark:text-stone-400 mb-1">
              <span>Budget Used (₹{cart.total} / ₹{cart.budget})</span>
              <span className={cart.remaining_budget < 0 ? 'text-red-600 font-semibold' : 'text-emerald-600 font-medium'}>
                ₹{cart.remaining_budget} left
              </span>
            </div>
            <div className="w-full h-2 bg-stone-200 dark:bg-stone-800 rounded-full overflow-hidden">
              <div
                className={`h-full transition-all ${budgetPct > 95 ? 'bg-red-500' : 'bg-orange-500'}`}
                style={{ width: `${budgetPct}%` }}
              />
            </div>
          </div>

          <button
            onClick={handlePreview}
            disabled={loading || !cart.all_items_valid || cart.items.length === 0}
            className="w-full py-2.5 px-4 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-40 text-white font-semibold text-sm transition cursor-pointer"
          >
            Preview &amp; Confirm Order (₹{cart.total})
          </button>
        </div>
      )}

      {preview && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-stone-900 rounded-2xl max-w-md max-h-[90dvh] overflow-y-auto w-full p-5 shadow-2xl border border-stone-200 dark:border-stone-800 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-stone-900 dark:text-stone-100">
                Order Preview &amp; Safety Receipt
              </h3>
              <span className="text-xs font-mono bg-stone-100 dark:bg-stone-800 px-2 py-1 rounded">
                {remaining ? Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0') : 'Expired'}
              </span>
            </div>

            <div className="text-sm text-stone-600 dark:text-stone-300 space-y-1">
              {preview.items.map(item=><div key={item.id} className="flex justify-between gap-2 border-b border-stone-200 pb-1">
                <span>{item.quantity} × {item.dish_name}</span><strong>₹{item.line_total}</strong>
              </div>)}
              <div><strong>Delivery city:</strong> {String(preview.safety_receipt.city)}</div>
              <div><strong>Restaurant:</strong> {preview.restaurant_name}</div>
              <div><strong>Estimated Delivery:</strong> ~{preview.eta_minutes} mins</div>
              <div><strong>Total:</strong> ₹{preview.total_amount} (Remaining budget: ₹{preview.remaining_budget})</div>
            </div>

            <div className="bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 rounded-xl p-3 text-xs text-emerald-800 dark:text-emerald-300 space-y-1">
              <div className="font-semibold flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4" /> Order checks
              </div>
              <div>Diet: {String(preview.safety_receipt.diet_checked)} | Allergens checked: {(preview.safety_receipt.allergens_checked as string[]).join(', ') || 'none'}</div>
              <p>Budget ₹{preview.budget} · Restaurant open</p>
              {!!preview.safety_receipt.requested_diet && <p>Requested diet: {String(preview.safety_receipt.requested_diet)}</p>}
              {!!preview.safety_receipt.eta_limit && <p>Time limit: {String(preview.safety_receipt.eta_limit)} min</p>}
              <div className="text-[11px] opacity-80">{String(preview.safety_receipt.disclaimer)}</div>
            </div>

            {preview.requires_high_value_confirm && <div role="alert" className="rounded-xl bg-amber-100 p-3 text-amber-950">
              <AlertTriangle className="inline w-4 h-4"/> ₹{preview.total_amount} exceeds ₹{preview.high_value_threshold}.
              {highValueConfirmed ? ' Confirm again to place this order.' : ' Two approvals required.'}
            </div>}
            <div className="flex gap-3 pt-2">
              <button
                onClick={() => setPreview(null)}
                className="flex-1 py-2.5 rounded-xl border border-stone-300 dark:border-stone-700 text-sm font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={remaining ? handlePlaceOrder : handlePreview}
                disabled={loading}
                className="flex-1 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-40 text-white text-sm font-semibold cursor-pointer"
              >
                {!remaining ? 'Refresh preview' : preview.requires_high_value_confirm ? (highValueConfirmed ? "Confirm again" : "Review high total") : "Place Simulated Order"}
              </button>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
};

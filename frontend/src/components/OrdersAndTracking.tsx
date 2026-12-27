import React, { useEffect, useState } from 'react';
import { Package, CheckCircle2, Clock, XCircle, RotateCcw } from 'lucide-react';
import type { Cart, Order } from '../types';
import { api, watchOrder, getToken } from '../services/api';

interface OrdersProps {
  onCartUpdated: (cart: Cart) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}

const STAGES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

export const OrdersAndTracking: React.FC<OrdersProps> = ({ onCartUpdated, onToast }) => {
  const [orders, setOrders] = useState<Order[]>([]);
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null);

  const loadOrders = async () => {
    try {
      const list = await api.getOrders();
      setOrders(list);
      if (list.length > 0 && !selectedOrder) setSelectedOrder(list[0]);
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to load orders', 'error');
    }
  };

  useEffect(() => {
    loadOrders();
  }, []);

  useEffect(() => {
    if (!selectedOrder) return;
    if (selectedOrder.status === 'DELIVERED' || selectedOrder.status === 'CANCELLED') return;
    const token = getToken();
    if (!token) return;

    return watchOrder(selectedOrder.id, (updated) => {
      setSelectedOrder(updated);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
    });

  }, [selectedOrder?.id, selectedOrder?.status]);

  const handleCancel = async (orderId: string) => {
    try {
      const updated = await api.cancelOrder(orderId);
      setSelectedOrder(updated);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      onToast(`Order ${orderId} cancelled.`, 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Cannot cancel order', 'error');
    }
  };

  const handleReorder = async (order: Order) => {
    try {
      await api.clearCart();
      let latestCart: Cart | null = null;
      for (const item of order.items) {
        latestCart = await api.addToCart(item.dish_id, item.quantity, false);
      }
      if (latestCart) onCartUpdated(latestCart);
      onToast('Revalidated & added previous order items to cart!', 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Reorder failed safety/budget check', 'error');
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="space-y-3">
        <h2 className="font-bold text-base flex items-center gap-2">
          <Package className="w-5 h-5 text-orange-600" /> Your Orders
        </h2>
        {orders.length === 0 ? (
          <div className="p-6 rounded-2xl bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-800 text-sm text-stone-500">
            No orders yet. Place a simulated order from Genie or Discovery!
          </div>
        ) : (
          orders.map((o) => (
            <div
              key={o.id}
              onClick={() => setSelectedOrder(o)}
              className={`p-4 rounded-2xl border cursor-pointer transition ${
                selectedOrder?.id === o.id
                  ? 'border-orange-500 bg-orange-50/40 dark:bg-orange-950/20'
                  : 'border-stone-200 dark:border-stone-800 bg-white dark:bg-stone-900'
              }`}
            >
              <div className="flex justify-between items-center">
                <span className="font-mono text-xs font-semibold">{o.id}</span>
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-stone-100 dark:bg-stone-800 font-medium">
                  {o.status}
                </span>
              </div>
              <div className="font-semibold text-sm mt-1">{o.restaurant_name}</div>
              <div className="text-xs text-stone-500 mt-0.5">
                ₹{o.total_amount} • {o.items.length} item(s) • ETA ~{o.eta_minutes}m
              </div>
            </div>
          ))
        )}
      </div>

      <div className="lg:col-span-2">
        {selectedOrder ? (
          <div className="bg-white dark:bg-stone-900 p-6 rounded-2xl border border-stone-200 dark:border-stone-800 space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-bold">{selectedOrder.restaurant_name}</h3>
                <p className="text-xs text-stone-500">
                  Order {selectedOrder.id} • Simulated Delivery to {selectedOrder.delivery_address} ({selectedOrder.delivery_city})
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => handleReorder(selectedOrder)}
                  className="px-3 py-1.5 rounded-xl border border-stone-200 dark:border-stone-700 text-xs font-medium flex items-center gap-1.5 hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> Reorder
                </button>
                {(selectedOrder.status === 'PLACED' || selectedOrder.status === 'ACCEPTED') && (
                  <button
                    onClick={() => handleCancel(selectedOrder.id)}
                    className="px-3 py-1.5 rounded-xl bg-red-50 text-red-600 border border-red-200 text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Cancel Order
                  </button>
                )}
              </div>
            </div>

            {selectedOrder.status !== 'CANCELLED' ? (
              <div className="grid grid-cols-5 gap-2">
                {STAGES.map((st, idx) => {
                  const curIdx = STAGES.indexOf(selectedOrder.status);
                  const done = idx <= curIdx;
                  return (
                    <div key={st} className="text-center space-y-1.5">
                      <div
                        className={`h-2 rounded-full ${
                          done ? 'bg-orange-600' : 'bg-stone-200 dark:bg-stone-800'
                        }`}
                      />
                      <div className={`text-[10px] font-semibold ${done ? 'text-orange-600' : 'text-stone-400'}`}>
                        {st.replace(/_/g, ' ')}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300 text-sm font-medium">
                This order was cancelled.
              </div>
            )}

            <div className="space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-stone-500">Items</h4>
              {selectedOrder.items.map((it, i) => (
                <div key={i} className="flex justify-between text-sm py-1 border-b border-stone-100 dark:border-stone-800">
                  <span>{it.quantity}x {it.dish_name}</span>
                  <span className="font-medium">₹{it.line_total}</span>
                </div>
              ))}
              <div className="flex justify-between font-bold text-sm pt-1">
                <span>Total</span>
                <span>₹{selectedOrder.total_amount}</span>
              </div>
            </div>

            <div className="space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-stone-500">Live Event Log</h4>
              {selectedOrder.status_history.map((ev, i) => (
                <div key={i} className="flex items-start gap-2.5 text-xs">
                  {ev.status === 'DELIVERED' ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  ) : (
                    <Clock className="w-4 h-4 text-orange-600 shrink-0 mt-0.5" />
                  )}
                  <div>
                    <span className="font-semibold">{ev.status}</span> — {ev.note}
                    <div className="text-[11px] text-stone-400">{new Date(ev.timestamp).toLocaleTimeString()}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="p-8 rounded-2xl bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-800 text-sm text-stone-500">
            Select an order to view live tracking.
          </div>
        )}
      </div>
    </div>
  );
};

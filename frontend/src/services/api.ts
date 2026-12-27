import type { ChatMessage, Cart, Order, OrderPreview, Restaurant, Dish, UserProfile } from '../types';

export const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export function getToken(): string | null {
  return localStorage.getItem('twiggy_token');
}

export function setToken(token: string | null) {
  if (token) localStorage.setItem('twiggy_token', token);
  else localStorage.removeItem('twiggy_token');
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data?.detail;
    const msg = typeof detail === 'string' ? detail : detail?.message || data?.message || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export const api = {
  conversations: () => request<{id:string;title:string}[]>('/api/conversations'),
  history: (id:string) => request<{messages:ChatMessage[]}>('/api/chat/history?conversation_id='+encodeURIComponent(id)),
  register: (body: Record<string, unknown>) =>
    request<{ access_token: string; profile: UserProfile }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  login: (body: Record<string, unknown>) =>
    request<{ access_token: string; profile: UserProfile }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getProfile: () => request<UserProfile>('/api/profile'),
  updateProfile: (body: Partial<UserProfile>) =>
    request<UserProfile>('/api/profile', { method: 'PATCH', body: JSON.stringify(body) }),

  getRestaurants: (params: Record<string, string | number | boolean | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<Restaurant[]>(`/api/restaurants?${qs.toString()}`);
  },
  getMenu: (restaurantId: string, includeIncompatible = true) =>
    request<{ restaurant: Restaurant; dishes: Dish[] }>(
      `/api/restaurants/${restaurantId}/menu?include_incompatible=${includeIncompatible}`
    ),
  getDishes: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<Dish[]>(`/api/dishes?${qs.toString()}`);
  },

  getCart: () => request<Cart>('/api/cart'),
  addToCart: (dish_id: string, quantity = 1, replace_cart = false) =>
    request<Cart>('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ dish_id, quantity, replace_cart }),
    }),
  updateCartItem: (itemId: string | number, quantity: number) =>
    request<Cart>(`/api/cart/items/${itemId}`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),
  swapCartItem: (line: number, dish_id: string, cart_version: number) =>
    request<Cart>(`/api/cart/items/${line}/swap`, {
      method: 'POST', body: JSON.stringify({dish_id, cart_version}),
    }),
  clearCart: () => request<Cart>('/api/cart', { method: 'DELETE' }),

  previewOrder: () => request<OrderPreview>('/api/orders/preview', { method: 'POST' }),
  placeOrder: (confirmation_id: string, high_value_confirm = false) =>
    request<Order>('/api/orders/place', {
      method: 'POST',
      body: JSON.stringify({ confirmation_id, high_value_confirm }),
    }),
  getOrders: () => request<Order[]>('/api/orders'),
  trackOrder: (orderId: string) => request<Order>(`/api/orders/${orderId}`),
  cancelOrder: (orderId: string) => request<Order>(`/api/orders/${orderId}/cancel`, { method: 'POST' }),

  getRecommendations: (city?: string, budget?: number) => {
    const qs = new URLSearchParams();
    if (city) qs.set('city', city);
    if (budget) qs.set('budget', String(budget));
    return request<{ city: string; time_slot: string; weather: { condition: string; temperature_c: number | null }; recommendations: Dish[] }>(
      `/api/recommendations?${qs.toString()}`
    );
  },
  getMealBuilder: (people: number, budget: number, city?: string) => {
    const qs = new URLSearchParams({ people: String(people), budget: String(budget) });
    if (city) qs.set('city', city);
    return request<{ restaurant_id?: string; restaurant_name?: string; items: Dish[]; total_price: number; remaining_budget: number }>(
      `/api/meal-builder?${qs.toString()}`
    );
  },
  getSecurityEvents: () => request<{ id: number; event_type: string; severity: string; details: Record<string, unknown>; created_at: string }[]>('/api/security/events'),
  getEvaluationResults: () => request<Record<string, unknown>[]>('/api/evaluations/results'),

  createGroup: (city: string, budget: number) =>
    request<{ id: string; invite_token: string; city: string; budget: number }>('/api/groups', {
      method: 'POST',
      body: JSON.stringify({ city, budget }),
    }),
  joinGroup: (invite_token: string) =>
    request<{ id: string; city: string; budget: number }>('/api/groups/join', {
      method: 'POST',
      body: JSON.stringify({ invite_token }),
    }),
  transferGroup: (id:string)=>request<Cart>(`/api/groups/${id}/transfer`,{method:"POST"}),
  getGroup: (groupId: string) => request<Record<string, unknown>>(`/api/groups/${groupId}`),
  addGroupItem: (groupId: string, dish_id: string, quantity = 1) =>
    request<Record<string, unknown>>(`/api/groups/${groupId}/items`, {
      method: 'POST',
      body: JSON.stringify({ dish_id, quantity }),
    }),
};

// Native EventSource cannot attach an Authorization header.
export function watchOrder(id: string, update: (order: Order) => void) {
  const controller = new AbortController();
  const signal = controller.signal;
  async function listen() {
    try {
      const res = await fetch(API_BASE + '/api/orders/' + encodeURIComponent(id) + '/events', {
        headers: { Authorization: 'Bearer ' + getToken() }, signal
      });
      if (res.status === 401 || res.status === 403 || res.status === 404) return;
      if (!res.ok || !res.body) throw Error('Tracking unavailable');
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      while (!signal.aborted) {
        const {done,value} = await reader.read();
        if (done) break;
        buffer += value;
        const frames = buffer.split('\n\n');
        buffer = frames.pop() || '';
        for (const frame of frames) {
          const data = frame.split('\n').find(line => line.startsWith('data:'));
          if (!data) continue;
          const order: Order = JSON.parse(data.slice(5));
          update(order);
          if (['DELIVERED','CANCELLED'].includes(order.status)) return;
        }
      }
    } catch { /* Retry transient disconnects while mounted. */ }
    if (!signal.aborted) window.setTimeout(() => { if (!signal.aborted) void listen(); }, 3000);
  }
  void listen();
  return () => controller.abort();
}

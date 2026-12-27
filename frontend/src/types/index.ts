export type DietType = 'veg' | 'nonveg' | 'jain' | 'eggetarian';

export interface UserProfile {
  user_id: string;
  email: string;
  name: string;
  address: string;
  city: string;
  lat?: number | null;
  lng?: number | null;
  diet: DietType;
  allergens: string[];
  default_budget: number;
  favorite_cuisines: string[];
  preferred_spice?: number | null;
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  estimated_eta_minutes: number;
  compatible_dish_count: number;
  min_dish_price?: number | null;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  restaurant_name?: string;
  name: string;
  veg_type: 'veg' | 'egg' | 'nonveg';
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number;
  is_compatible: boolean;
  rejection_reason?: string | null;
  safety_note: string;
  reasons?: string[];
}

export interface CartItem {
  id: number;
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface Cart {
  cart_version: number;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  items: CartItem[];
  subtotal: number;
  total: number;
  budget: number;
  remaining_budget: number;
  eta_minutes?: number | null;
  all_items_valid: boolean;
  validation_errors: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  items: CartItem[];
  total_amount: number;
  budget: number;
  remaining_budget: number;
  eta_minutes: number;
  requires_high_value_confirm: boolean;
  high_value_threshold: number;
  expires_at: string;
  safety_receipt: Record<string, unknown>;
}

export interface Order {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';
  total_amount: number;
  eta_minutes: number;
  delivery_address: string;
  delivery_city: string;
  created_at: string;
  updated_at: string;
  items: { dish_id: string; dish_name: string; unit_price: number; quantity: number; line_total: number }[];
  status_history: { status: string; note: string; timestamp: string }[];
}

export interface ToolTrace {
  tool: string;
  args: Record<string, unknown>;
  ok: boolean;
  duration_ms?: number;
  error_code?: string | null;
}

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  tool_calls?: ToolTrace[];
  error?: boolean;
}

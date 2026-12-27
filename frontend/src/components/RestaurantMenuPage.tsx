import React, { useEffect, useState } from 'react';
import { ArrowLeft, Star, Clock, Search, Flame, Plus, ShieldCheck, AlertCircle } from 'lucide-react';
import type { Cart, Dish, Restaurant, UserProfile } from '../types';
import { api } from '../services/api';
import { getDishImage, getRestaurantImage } from '../utils/foodImages';

interface RestaurantMenuPageProps {
  restaurant: Restaurant;
  profile: UserProfile;
  onBack: () => void;
  onCartUpdated: (cart: Cart) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}

const VegDot: React.FC<{ vegType: string; jain?: boolean }> = ({ vegType, jain }) => {
  const isVeg = vegType === 'veg';
  const isEgg = vegType === 'egg';
  const border = isVeg ? 'border-emerald-600' : isEgg ? 'border-amber-500' : 'border-red-600';
  const dot = isVeg ? 'bg-emerald-600' : isEgg ? 'bg-amber-500' : 'bg-red-600';
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`w-4 h-4 rounded-sm border-2 ${border} flex items-center justify-center bg-white dark:bg-stone-900`}>
        <span className={`w-2 h-2 rounded-full ${dot}`} />
      </span>
      {jain && (
        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
          Jain
        </span>
      )}
    </span>
  );
};

export const RestaurantMenuPage: React.FC<RestaurantMenuPageProps> = ({
  restaurant,
  profile,
  onBack,
  onCartUpdated,
  onToast,
}) => {
  const [compare, setCompare] = useState<Dish[]>([]);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [vegOnly, setVegOnly] = useState(false);
  const [maxSpice, setMaxSpice] = useState<number>(5);
  const [hideBlocked, setHideBlocked] = useState(false);

  useEffect(() => {
    setLoading(true);
    api
      .getMenu(restaurant.id, true)
      .then((res) => setDishes(res.dishes))
      .catch((e) => onToast(e instanceof Error ? e.message : 'Failed to load menu', 'error'))
      .finally(() => setLoading(false));
  }, [restaurant.id]);

  const handleAdd = async (dishId: string) => {
    try {
      const cart = await api.addToCart(dishId, 1, false);
      onCartUpdated(cart);
      onToast('Added to cart!', 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Could not add dish', 'error');
    }
  };

  const filtered = dishes.filter((d) => {
    if (search && !d.name.toLowerCase().includes(search.toLowerCase())) return false;
    if (vegOnly && d.veg_type !== 'veg') return false;
    if (d.spice_level > maxSpice) return false;
    if (hideBlocked && !d.is_compatible) return false;
    return true;
  });

  return (
    <div className="space-y-6 pb-20">
      <button
        onClick={onBack}
        className="inline-flex items-center gap-2 text-sm font-semibold text-stone-600 dark:text-stone-300 hover:text-orange-600 cursor-pointer"
      >
        <ArrowLeft className="w-4 h-4" /> Back to Restaurants
      </button>

      {/* Restaurant Hero */}
      <div className="bg-white dark:bg-stone-900 rounded-3xl border border-stone-200/80 dark:border-stone-800 shadow-sm overflow-hidden">
        <div className="h-44 md:h-56 relative">
          <img
            src={getRestaurantImage(restaurant.cuisine, restaurant.name)}
            alt={`${restaurant.name} illustrative food banner`}
            className="w-full h-full object-cover"
          />
          <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/25 to-transparent flex flex-col justify-end p-6 text-white">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <span className="text-xs font-semibold bg-orange-600 px-2.5 py-1 rounded-full">
                  {restaurant.cuisine}
                </span>
                <h1 className="text-2xl md:text-3xl font-extrabold mt-2">{restaurant.name}</h1>
                <p className="text-xs text-stone-200 mt-1">{restaurant.city} • {restaurant.open_hours}</p>
              </div>
              <div className="flex items-center gap-3">
                <div className="bg-white text-stone-900 px-3 py-1.5 rounded-xl font-bold text-sm flex items-center gap-1 shadow">
                  <Star className="w-4 h-4 fill-amber-400 text-amber-400" /> {restaurant.rating}
                </div>
                <div className="bg-black/50 backdrop-blur-sm px-3 py-1.5 rounded-xl font-semibold text-sm flex items-center gap-1.5">
                  <Clock className="w-4 h-4 text-orange-400" /> {restaurant.estimated_eta_minutes} mins
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="p-4 flex flex-wrap items-center justify-between gap-3 bg-stone-50/70 dark:bg-stone-900 border-t border-stone-100 dark:border-stone-800 text-xs">
          <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-400 font-medium">
            <ShieldCheck className="w-4 h-4" />
            Menu screened for your {profile.diet} diet
            {profile.allergens.length > 0 && ` & ${profile.allergens.join(', ')} allergy`}.
          </div>
          <span className="text-stone-400">Food photos are illustrative visuals</span>
        </div>
      </div>

      {/* Menu Filters */}
      <div className="bg-white dark:bg-stone-900 p-3.5 rounded-2xl border border-stone-200/80 dark:border-stone-800 flex flex-wrap items-center gap-3">
        <div className="flex-1 min-w-[180px] relative">
          <Search className="w-4 h-4 absolute left-3 top-2.5 text-stone-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search dishes in this menu..."
            className="w-full pl-9 pr-3 py-2 rounded-xl bg-stone-100 dark:bg-stone-800 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
          />
        </div>
        <button
          onClick={() => setVegOnly(!vegOnly)}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold border cursor-pointer ${
            vegOnly ? 'bg-emerald-600 text-white border-emerald-600' : 'border-stone-200 dark:border-stone-700'
          }`}
        >
          Pure Veg
        </button>
        <button
          onClick={() => setHideBlocked(!hideBlocked)}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold border cursor-pointer ${
            hideBlocked ? 'bg-orange-600 text-white border-orange-600' : 'border-stone-200 dark:border-stone-700'
          }`}
        >
          Safe Only
        </button>
        <div className="flex items-center gap-2 text-xs">
          <span className="text-stone-500">Max Spice:</span>
          <select
            value={maxSpice}
            onChange={(e) => setMaxSpice(Number(e.target.value))}
            className="px-2.5 py-1.5 rounded-xl bg-stone-100 dark:bg-stone-800 font-semibold"
          >
            {[5, 4, 3, 2, 1, 0].map((s) => (
              <option key={s} value={s}>{s}/5</option>
            ))}
          </select>
        </div>
      </div>

      {/* Dish List */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-32 rounded-2xl bg-stone-200 dark:bg-stone-800 animate-pulse" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {compare.length > 0 && <section className="rounded-xl border border-orange-300 p-4 col-span-full">
            <button className="float-right text-orange-600" onClick={()=>setCompare([])}>Clear</button>
            <h3 className="font-bold">Compare up to 3 dishes</h3>
            {compare.map(item=><div key={item.id} className="border-t py-2 text-sm">
              <strong>{item.name}</strong> · ₹{item.price} · ★ {item.rating} · {item.eta_minutes} min · Spice {item.spice_level}/5
              <p>{item.veg_type} · Listed allergens {item.allergens.join(', ') || 'none listed'} · {item.is_compatible ? 'Profile match' : item.rejection_reason}</p>
            </div>)}
          </section>}
          {filtered.map((d) => (
            <div
              key={d.id}
              className={`p-4 rounded-2xl border bg-white dark:bg-stone-900 flex gap-4 justify-between transition ${
                d.is_compatible
                  ? 'border-stone-200/80 dark:border-stone-800 hover:shadow-md'
                  : 'border-stone-200 dark:border-stone-800 opacity-65 bg-stone-50 dark:bg-stone-900/50'
              }`}
            >
              <div className="flex-1 space-y-1.5">
                <div className="flex items-center gap-2">
                  <VegDot vegType={d.veg_type} jain={d.jain_friendly} />
                  <span className="text-[11px] flex items-center gap-0.5 text-orange-600 font-semibold">
                    <Flame className="w-3 h-3" /> {d.spice_level}/5
                  </span>
                </div>
                <label className="text-xs"><input type="checkbox" checked={compare.includes(d)} disabled={compare.length >= 3 && !compare.includes(d)} onChange={e=>setCompare(e.target.checked ? [...compare,d] : compare.filter(x=>x!==d))}/> Compare · {d.id}</label>
                <h3 className="font-bold text-base text-stone-900 dark:text-stone-100">{d.name}</h3>
                <div className="text-sm font-bold text-stone-900 dark:text-stone-100">₹{d.price}</div>
                <div className="text-xs text-stone-500">
                  ★ {d.rating} • ~{d.eta_minutes} mins
                  {d.allergens.length > 0 && ` • Allergens: ${d.allergens.join(', ')}`}
                </div>
                {!d.is_compatible && d.rejection_reason && (
                  <div className="text-[11px] text-red-600 font-medium flex items-center gap-1 pt-0.5">
                    <AlertCircle className="w-3.5 h-3.5 shrink-0" /> {d.rejection_reason}
                  </div>
                )}
              </div>

              <div className="relative w-28 shrink-0 flex flex-col items-center">
                <img
                  src={getDishImage(d.name, restaurant.cuisine)}
                  alt={`${d.name} illustrative visual`}
                  loading="lazy"
                  className="w-28 h-24 rounded-2xl object-cover shadow-xs"
                />
                <button
                  onClick={() => handleAdd(d.id)}
                  disabled={!d.is_compatible || !restaurant.is_open}
                  className="-mt-4 px-5 py-1.5 rounded-xl bg-white dark:bg-stone-800 border border-orange-200 dark:border-stone-700 text-orange-600 hover:bg-orange-600 hover:text-white disabled:opacity-50 font-extrabold text-xs shadow-md transition flex items-center gap-1 cursor-pointer"
                >
                  {d.is_compatible && restaurant.is_open ? (
                    <>
                      <Plus className="w-3.5 h-3.5" /> ADD
                    </>
                  ) : (
                    'UNAVAILABLE'
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

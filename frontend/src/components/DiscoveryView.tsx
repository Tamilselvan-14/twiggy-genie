import React, { useEffect, useState } from 'react';
import {
  Search,
  Star,
  Clock,
  Sparkles,
  CloudSun,
  MapPin,
  ChefHat,
  ShieldCheck,
} from 'lucide-react';
import type { Cart, Dish, Restaurant, UserProfile } from '../types';
import { api } from '../services/api';
import { CATEGORY_CAROUSEL, getDishImage, getRestaurantImage } from '../utils/foodImages';
import { RestaurantMenuPage } from './RestaurantMenuPage';

interface DiscoveryViewProps {
  profile: UserProfile;
  searchInputRef?: React.RefObject<HTMLInputElement | null>;
  onCartUpdated: (cart: Cart) => void;
  onOpenGenie: () => void;
  onChangeCity: () => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}

const VegBadge: React.FC<{ vegType: string; jain?: boolean }> = ({ vegType, jain }) => {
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

export const DiscoveryView: React.FC<DiscoveryViewProps> = ({
  profile,
  searchInputRef,
  onCartUpdated,
  onOpenGenie,
  onChangeCity,
  onToast,
}) => {
  const city = profile.city;
  const [query, setQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('All');
  const [fastOnly, setFastOnly] = useState(false);
  const [under300, setUnder300] = useState(false);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(true);
  const requestId = React.useRef(0);
  const [selectedRest, setSelectedRest] = useState<Restaurant | null>(null);
  const [recs, setRecs] = useState<{
    city: string;
    time_slot: string;
    weather: { condition: string; temperature_c: number | null };
    recommendations: Dish[];
  } | null>(null);
  const [mealPeople, setMealPeople] = useState(2);
  const [mealBudget, setMealBudget] = useState(profile.default_budget);
  const [mealPlan, setMealPlan] = useState<{
    restaurant_name?: string;
    items: Dish[];
    total_price: number;
    remaining_budget: number;
  } | null>(null);

  const loadRestaurants = async (catOverride?: string, queryOverride?: string) => {
    const current = ++requestId.current;
    setLoading(true);
    const activeCat = catOverride ?? selectedCategory;
    const activeQuery = queryOverride ?? query;
    try {
      const data = await api.getRestaurants({
        city,
        cuisine: activeCat !== 'All' ? activeCat : undefined,
        query: activeQuery || undefined,
        max_price: under300 ? 300 : undefined,
        max_eta: fastOnly ? 30 : undefined,
        is_open_only: false,
        respect_profile: true,
        limit: 30,
      });
      if (current === requestId.current) setRestaurants(data);
    } catch (e: unknown) {
      if (current !== requestId.current) return;
      setRestaurants([]);
      onToast(e instanceof Error ? e.message : 'Could not load restaurants', 'error');
    } finally {
      if (current === requestId.current) setLoading(false);
    }
  };

  useEffect(() => {
    loadRestaurants();
  }, [city, fastOnly, under300]);
  useEffect(() => {
    let active = true;
    setRecs(null);
    setMealPlan(null);
    api.getRecommendations(city, profile.default_budget).then(data => { if (active) setRecs(data); }).catch(() => {});
    return () => { active = false; };
  }, [city, profile.default_budget]);

  const handleAdd = async (dishId: string) => {
    try {
      const cart = await api.addToCart(dishId, 1, false);
      onCartUpdated(cart);
      onToast('Added to cart!', 'success');
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Could not add dish', 'error');
    }
  };

  const runMealBuilder = async () => {
    try {
      const plan = await api.getMealBuilder(mealPeople, mealBudget, city);
      setMealPlan(plan);
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Meal planner unavailable', 'error');
    }
  };

  if (selectedRest) {
    return (
      <RestaurantMenuPage
        restaurant={selectedRest}
        profile={profile}
        onBack={() => setSelectedRest(null)}
        onCartUpdated={onCartUpdated}
        onToast={onToast}
      />
    );
  }

  const popularRestaurants = [...restaurants].sort((a, b) => Number(b.is_open)-Number(a.is_open) || b.rating - a.rating).slice(0, 6);
  const nearbyRestaurants = [...restaurants].sort((a, b) => Number(b.is_open)-Number(a.is_open) || a.estimated_eta_minutes - b.estimated_eta_minutes);

  return (
    <div className="space-y-8 pb-36 lg:pb-10">
      {/* Hero Banner */}
      <div className="relative rounded-3xl overflow-hidden shadow-md bg-orange-600 text-white">
        <img
          src="/images/food/hero.jpg"
          alt="Illustrative Indian food spread banner"
          className="absolute inset-0 w-full h-full object-cover"
        />
        <div className="relative z-10 bg-gradient-to-r from-stone-950/85 via-stone-900/65 to-transparent p-6 md:p-10 max-w-2xl space-y-3">
          <div className="inline-flex items-center gap-2 text-xs font-semibold bg-white/20 backdrop-blur-sm px-3 py-1 rounded-full">
            <MapPin className="w-3.5 h-3.5" /> {city}
            {recs && (
              <>
                <span>•</span>
                <CloudSun className="w-3.5 h-3.5" /> {recs.time_slot} • {recs.weather.condition}
                {recs.weather.temperature_c !== null && ` ${recs.weather.temperature_c}°C`}
              </>
            )}
          </div>
          <h1 className="text-2xl md:text-4xl font-extrabold tracking-tight leading-tight">
            What’s cooking in {city}?
          </h1>
          <p className="text-orange-50 text-sm">
            Find local favourites for your <strong>{profile.diet}</strong> diet
            {profile.allergens.length > 0 && ` & ${profile.allergens.join(', ')} allergy`}.
          </p>
          <div className="pt-1 flex flex-wrap gap-3">
            <button
              onClick={onOpenGenie}
              className="px-5 py-2.5 rounded-2xl bg-white text-orange-600 font-bold text-sm shadow-md hover:bg-orange-50 transition flex items-center gap-2 cursor-pointer"
            >
              <Sparkles className="w-4 h-4" /> Ask Genie
            </button>
          </div>
        </div>
      </div>

      {/* Search & Quick Filters */}
      <div className="bg-white dark:bg-stone-900 p-3.5 rounded-2xl border border-stone-200/80 dark:border-stone-800 shadow-xs flex flex-wrap gap-3 items-center">
        <button type="button" onClick={onChangeCity} title="Change delivery city and address in Profile"
          className="flex items-center gap-2 px-3 py-2 rounded-xl bg-orange-50 dark:bg-stone-800 text-orange-700 dark:text-orange-400 text-sm font-bold cursor-pointer">
          <MapPin className="h-4 w-4" /> {city} · Change
        </button>
        <div className="flex-1 min-w-[200px] relative">
          <Search className="w-4 h-4 absolute left-3.5 top-3 text-stone-400" />
          <input
            ref={searchInputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && loadRestaurants()}
            placeholder="Search dishes or restaurants"
            className="w-full pl-10 pr-20 py-2.5 rounded-xl bg-stone-100/90 dark:bg-stone-800 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
          />
          <button
            type="button"
            onClick={()=>loadRestaurants()}
            title="Search restaurants and dishes"
            className="absolute right-2 top-1.5 px-3 py-1.5 text-xs font-bold text-white bg-orange-600 hover:bg-orange-700 rounded-lg cursor-pointer"
          >Search
          </button>
        </div>
        <button
          onClick={() => setFastOnly(!fastOnly)}
          className={`px-3.5 py-2 rounded-xl text-xs font-bold border transition cursor-pointer ${
            fastOnly
              ? 'bg-orange-600 text-white border-orange-600'
              : 'border-stone-200 dark:border-stone-700 text-stone-700 dark:text-stone-300'
          }`}
        >
          Under 30 mins
        </button>
        <button
          onClick={() => setUnder300(!under300)}
          className={`px-3.5 py-2 rounded-xl text-xs font-bold border transition cursor-pointer ${
            under300
              ? 'bg-orange-600 text-white border-orange-600'
              : 'border-stone-200 dark:border-stone-700 text-stone-700 dark:text-stone-300'
          }`}
        >
          Under ₹300
        </button>
      </div>

      {/* Horizontal Food Category Carousel */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-extrabold tracking-tight">What&apos;s on your mind?</h2>
          <span className="text-[11px] text-stone-400">Illustrative food visuals</span>
        </div>
        <div className="flex gap-4 overflow-x-auto pb-2">
          {CATEGORY_CAROUSEL.map((cat) => {
            const active = selectedCategory === cat.filter;
            return (
              <button
                key={cat.label}
                onClick={() => {
                  setSelectedCategory(cat.filter);
                  loadRestaurants(cat.filter);
                }}
                className="shrink-0 flex flex-col items-center gap-2 group cursor-pointer"
              >
                <div
                  className={`w-20 h-20 rounded-full p-1 transition ${
                    active ? 'ring-3 ring-orange-600 bg-orange-50' : 'bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-800'
                  }`}
                >
                  <img
                    src={cat.image}
                    alt={`${cat.label} category illustration`}
                    loading="lazy"
                    className="w-full h-full rounded-full object-cover group-hover:scale-105 transition"
                  />
                </div>
                <span className={`text-xs font-bold ${active ? 'text-orange-600' : 'text-stone-700 dark:text-stone-300'}`}>
                  {cat.label}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {loading && <p role="status" className="animate-pulse text-sm text-stone-500">Finding restaurants in {city}…</p>}
      {!loading && !restaurants.length && <p role="status" className="text-sm">No matching restaurants. Try another dish or clear a filter.</p>}
      {/* Personalized Recommendations */}
      {!query && selectedCategory === "All" && !fastOnly && !under300 && recs && recs.recommendations.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-extrabold tracking-tight flex items-center gap-2">
            <ChefHat className="w-5 h-5 text-orange-600" /> Recommended for You ({recs.time_slot})
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {recs.recommendations.slice(0, 3).map((d) => (
              <div
                key={d.id}
                className="bg-white dark:bg-stone-900 p-4 rounded-2xl border border-stone-200/80 dark:border-stone-800 shadow-xs flex gap-3.5 justify-between hover:shadow-md transition"
              >
                <div className="flex-1 flex flex-col justify-between">
                  <div>
                    <VegBadge vegType={d.veg_type} jain={d.jain_friendly} />
                    <h3 className="font-bold text-sm mt-1.5 line-clamp-1">{d.name}</h3>
                    <p className="text-xs text-stone-500 line-clamp-1">{d.restaurant_name}</p>
                    <p className="text-xs text-stone-500 mt-1">₹{d.price} • {d.eta_minutes} mins</p>
                  </div>
                  <button
                    onClick={() => handleAdd(d.id)}
                    className="mt-3 w-fit px-4 py-1.5 rounded-xl bg-orange-50 dark:bg-orange-950/40 text-orange-600 hover:bg-orange-600 hover:text-white font-bold text-xs transition cursor-pointer"
                  >
                    + ADD
                  </button>
                </div>
                <img
                  src={getDishImage(d.name)}
                  alt={`${d.name} illustrative visual`}
                  loading="lazy"
                  className="w-24 h-24 rounded-2xl object-cover shrink-0"
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Popular Restaurants */}
      {!loading && popularRestaurants.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-extrabold tracking-tight">Popular Restaurants in {city}</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {popularRestaurants.map((r) => (
              <div
                key={`pop-${r.id}`} role="button" tabIndex={0}
                onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setSelectedRest(r)}}}
                onClick={() => setSelectedRest(r)}
                className="bg-white dark:bg-stone-900 rounded-2xl border border-stone-200/80 dark:border-stone-800 hover:-translate-y-1 hover:shadow-lg transition overflow-hidden cursor-pointer flex flex-col justify-between group"
              >
                <div className="relative aspect-[1.9] overflow-hidden">
                  <img
                    src={getRestaurantImage(r.cuisine, r.name)}
                    alt={`${r.name} illustrative food visual`}
                    loading="lazy"
                    className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                  />
                  <div className="absolute top-3 left-3 bg-emerald-700 text-white px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 shadow">
                    <Star className="w-3.5 h-3.5 fill-white text-white" /> {r.rating}
                  </div>
                  <div className="absolute top-3 right-3 bg-black/70 text-white px-2.5 py-1 rounded-full text-xs font-semibold flex items-center gap-1">
                    <Clock className="w-3 h-3 text-orange-400" /> {r.estimated_eta_minutes}m
                  </div>
                  {!r.is_open && (
                    <div className="absolute inset-0 bg-black/50 flex items-center justify-center">
                      <span className="bg-red-600 text-white text-xs font-bold px-3 py-1 rounded-full">
                        CURRENTLY CLOSED
                      </span>
                    </div>
                  )}
                </div>
                <div className="p-4 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-bold text-base group-hover:text-orange-600 transition line-clamp-1">
                      {r.name}
                    </h3>
                  </div>
                  <p className="text-xs text-stone-500">{r.cuisine} • {r.city}</p>
                  <div className="pt-2 flex items-center justify-between text-xs border-t border-stone-100 dark:border-stone-800">
                    <span className="text-emerald-600 font-semibold flex items-center gap-1">
                      <ShieldCheck className="w-3.5 h-3.5" /> {r.compatible_dish_count} matching dishes
                    </span>
                    {r.min_dish_price && <span className="text-stone-500">From ₹{r.min_dish_price}</span>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Meal Combinations & Budget Choices */}
      <div className="bg-white dark:bg-stone-900 p-5 rounded-3xl border border-stone-200/80 dark:border-stone-800 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-bold text-base flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-orange-600" /> Budget Meal Combos
            </h2>
            <p className="text-xs text-stone-500">Curated safe combinations under your chosen budget.</p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span>People:</span>
            <input
              type="number"
              min={1}
              max={10}
              value={mealPeople}
              onChange={(e) => setMealPeople(Number(e.target.value))}
              className="w-14 px-2.5 py-1.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800 font-bold"
            />
            <span>Max ₹</span>
            <input
              type="number"
              min={100}
              value={mealBudget}
              onChange={(e) => setMealBudget(Number(e.target.value))}
              className="w-20 px-2.5 py-1.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800 font-bold"
            />
            <button
              onClick={runMealBuilder}
              className="px-4 py-1.5 rounded-xl bg-orange-600 hover:bg-orange-700 text-white font-bold cursor-pointer"
            >
              Build Combo
            </button>
          </div>
        </div>
        {mealPlan && !mealPlan.items.length && <p>No complete meal fits. Try fewer dishes or review your profile budget.</p>}
        {mealPlan && mealPlan.items.length > 0 && (
          <div className="p-3.5 rounded-2xl bg-orange-50/70 dark:bg-stone-800/60 text-xs space-y-2">
            <div className="font-bold">
              {mealPlan.restaurant_name} — Total ₹{mealPlan.total_price} (₹{mealPlan.remaining_budget} remaining)
            </div>
            <div className="flex flex-wrap gap-2">
              {mealPlan.items.map((it) => (
                <button
                  key={it.id}
                  onClick={() => handleAdd(it.id)}
                  className="px-3 py-1.5 rounded-xl bg-white dark:bg-stone-900 border border-orange-200 dark:border-stone-700 hover:border-orange-500 font-semibold cursor-pointer"
                >
                  + {it.name} (₹{it.price})
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Nearby Fast Delivery Restaurants */}
      {!loading && nearbyRestaurants.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-extrabold tracking-tight">Restaurants Near You</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {nearbyRestaurants.map((r) => (
              <div
                key={`near-${r.id}`}
                onClick={() => setSelectedRest(r)}
                className="bg-white dark:bg-stone-900 p-3.5 rounded-2xl border border-stone-200/80 dark:border-stone-800 hover:shadow-md transition cursor-pointer flex gap-3.5 items-center"
              >
                <img
                  src={getRestaurantImage(r.cuisine, r.name)}
                  alt={`${r.name} illustrative visual`}
                  loading="lazy"
                  className="w-20 h-20 rounded-2xl object-cover shrink-0"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-bold text-sm truncate">{r.name}</h3>
                    <span className="text-xs font-bold text-emerald-700 flex items-center gap-0.5 shrink-0">
                      <Star className="w-3 h-3 fill-white text-white" /> {r.rating}
                    </span>
                  </div>
                  <p className="text-xs text-stone-500 truncate">{r.cuisine}</p>
                  <div className="mt-1.5 flex items-center justify-between text-xs">
                    <span className="font-semibold text-orange-600">{r.estimated_eta_minutes} mins</span>
                    <span className={r.is_open ? 'text-stone-500' : 'text-red-500 font-semibold'}>
                      {r.is_open ? `${r.compatible_dish_count} dishes` : 'Closed'}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

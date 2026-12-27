import React, { useState } from 'react';
import { Sparkles, ShieldCheck, UtensilsCrossed } from 'lucide-react';
import type { DietType, UserProfile } from '../types';
import { api, setToken } from '../services/api';

interface AuthViewProps {
  onAuthenticated: (profile: UserProfile) => void;
}

export const AuthView: React.FC<AuthViewProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('Foodie');
  const [city, setCity] = useState('Bengaluru');
  const [diet, setDiet] = useState<DietType>('veg');
  const [allergens, setAllergens] = useState('peanut');
  const [budget, setBudget] = useState(500);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await api.login({ email, password })
          : await api.register({
              email,
              password,
              name,
              city,
              diet,
              allergens: allergens.split(',').map((s) => s.trim()).filter(Boolean),
              default_budget: Number(budget),
            });
      setToken(res.access_token);
      onAuthenticated(res.profile);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-orange-50 via-white to-amber-50 dark:from-stone-950 dark:via-stone-900 dark:to-stone-950 flex items-center justify-center p-4">
      <div className="max-w-4xl w-full grid grid-cols-1 md:grid-cols-2 bg-white dark:bg-stone-900 rounded-3xl shadow-xl border border-stone-200 dark:border-stone-800 overflow-hidden">
        <div className="p-8 bg-orange-600 text-white flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 font-bold text-xl">
              <UtensilsCrossed className="w-6 h-6" /> Twiggy Genie
            </div>
            <p className="text-orange-100 text-sm mt-1">Your Cravings. Our Intelligence.</p>
            <h1 className="text-3xl font-extrabold mt-8 leading-tight">
              Fresh, Safe Meals Delivered Fast.
            </h1>
            <p className="text-orange-100 text-sm mt-3">
              Discover 120+ kitchens and 3,000+ dishes across 6 Indian cities, tailored to your diet, allergies, and budget.
            </p>
          </div>
          <div className="space-y-2 text-xs text-orange-100 mt-8">
            <div className="flex items-center gap-2"><ShieldCheck className="w-4 h-4" /> Strict Allergen &amp; Diet Screening</div>
            <div className="flex items-center gap-2"><Sparkles className="w-4 h-4" /> Smart Craving Concierge &amp; Live Tracking</div>
          </div>
        </div>

        <div className="p-8">
          <div className="flex gap-2 mb-6 bg-stone-100 dark:bg-stone-800 p-1 rounded-xl">
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`flex-1 py-2 rounded-lg text-sm font-semibold cursor-pointer ${
                mode === 'login' ? 'bg-white dark:bg-stone-900 shadow-sm text-orange-600' : 'text-stone-500'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode('register')}
              className={`flex-1 py-2 rounded-lg text-sm font-semibold cursor-pointer ${
                mode === 'register' ? 'bg-white dark:bg-stone-900 shadow-sm text-orange-600' : 'text-stone-500'
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5 text-sm">
            {mode === 'register' && (
              <div>
                <label className="block text-xs font-medium text-stone-500 mb-1">Full Name</label>
                <input required value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-stone-500 mb-1">Email</label>
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-500 mb-1">Password</label>
              <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
            </div>
            {mode === 'register' && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-stone-500 mb-1">City</label>
                  <select value={city} onChange={(e) => setCity(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800">
                    {['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'].map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-stone-500 mb-1">Diet</label>
                  <select value={diet} onChange={(e) => setDiet(e.target.value as DietType)} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800">
                    <option value="veg">Veg</option>
                    <option value="jain">Jain</option>
                    <option value="eggetarian">Eggetarian</option>
                    <option value="nonveg">Non-Veg</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-stone-500 mb-1">Allergens</label>
                  <input value={allergens} onChange={(e) => setAllergens(e.target.value)} placeholder="peanut, dairy" className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-stone-500 mb-1">Budget (₹)</label>
                  <input type="number" min={50} value={budget} onChange={(e) => setBudget(Number(e.target.value))} className="w-full px-3 py-2 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-800" />
                </div>
              </div>
            )}
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 text-white font-semibold cursor-pointer"
            >
              {loading ? 'Please wait...' : mode === 'login' ? 'Sign In' : 'Create Account & Start'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

import { useEffect, useRef, useState } from 'react';
import {
  Sparkles,
  Home,
  Search,
  Package,
  Users,
  User as UserIcon,
  LogOut,
  Moon,
  Sun,
  UtensilsCrossed,
  ShoppingBag,
  X,
} from 'lucide-react';
import type { Cart, Order, UserProfile } from './types';
import { api, getToken, setToken } from './services/api';
import { AuthView } from './components/AuthView';
import { GenieChat } from './components/GenieChat';
import { DiscoveryView } from './components/DiscoveryView';
import { CartSidebar } from './components/CartSidebar';
import { OrdersAndTracking } from './components/OrdersAndTracking';
import { EvalAndSecurityDashboard, MCPGuideView, GroupOrderView, SettingsView } from './components/Dashboards';

type Tab = 'discover' | 'genie' | 'orders' | 'groups' | 'settings';

export function App() {
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [activeOrder, setActiveOrder] = useState<Order | null>(null);
  const [tab, setTab] = useState<Tab>(location.hash.startsWith('#group=') ? 'groups' : 'discover');
  const [dark, setDark] = useState(false);
  const [toast, setToast] = useState<{ msg: string; type: 'success' | 'error' } | null>(null);
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false);
  const [booting, setBooting] = useState(true);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const showToast = (msg: string, type: 'success' | 'error' = 'success') => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    const tok = getToken();
    if (!tok) {
      setBooting(false);
      return;
    }
    Promise.all([api.getProfile(), api.getCart(), api.getOrders()])
      .then(([p, c, orders]) => {
        setProfile(p);
        setCart(c);
        if (orders.length > 0) setActiveOrder(orders[0]);
      })
      .catch(() => setToken(null))
      .finally(() => setBooting(false));
  }, []);

  const handleAuth = async (p: UserProfile) => {
    setProfile(p);
    try {
      setCart(await api.getCart());
    } catch {
      /* ignore */
    }
  };

  const handleLogout = () => {
    setToken(null);
    setProfile(null);
    setCartDrawerOpen(false);
    setTab("discover");
    setCart(null);
    setActiveOrder(null);
  };

  if (booting) {
    return (
      <div className="min-h-screen bg-[#FFFBF7] flex items-center justify-center text-stone-500 font-semibold">
        Loading Twiggy Genie...
      </div>
    );
  }

  if (!profile) {
    return <AuthView onAuthenticated={handleAuth} />;
  }

  const cartCount = cart?.items.reduce((sum, i) => sum + i.quantity, 0) || 0;

  return (
    <div className={dark ? 'dark' : ''}>
      <div className="min-h-screen bg-stone-50 dark:bg-stone-950 text-stone-900 dark:text-stone-100 flex flex-col">
        {/* Sticky Top Navigation */}
        <header className="sticky top-0 z-30 bg-white/95 dark:bg-stone-900/95 backdrop-blur-md border-b border-stone-200/80 dark:border-stone-800">
          <div className="max-w-7xl mx-auto px-4 h-16 flex items-center justify-between gap-4">
            <div className="flex items-center gap-6">
              <button
                onClick={() => setTab('discover')}
                className="flex items-center gap-2 font-extrabold text-orange-600 text-lg tracking-tight cursor-pointer"
              >
                <span className="w-8 h-8 rounded-xl bg-orange-600 text-white flex items-center justify-center shadow-xs">
                  <UtensilsCrossed className="w-4 h-4" />
                </span>
                Twiggy Genie
              </button>

              <nav className="hidden lg:flex items-center gap-1">
                {[
                  { id: 'discover', label: 'Home' },
                  { id: 'genie', label: 'Genie AI' },
                  { id: 'orders', label: 'Orders' },
                  { id: 'groups', label: 'Group Order' },
                  { id: 'settings', label: 'Profile' },
                ].map((item) => (
                  <button
                    key={item.id}
                    onClick={() => setTab(item.id as Tab)}
                    className={`px-3.5 py-2 rounded-xl text-sm font-semibold transition cursor-pointer ${
                      tab === item.id
                        ? 'bg-orange-50 dark:bg-orange-950/40 text-orange-600'
                        : 'text-stone-600 dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800'
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </nav>
            </div>

            <div className="flex items-center gap-1 sm:gap-2.5">
              <button
                onClick={() => setTab('genie')}
                className="hidden lg:inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-xs font-bold shadow-xs cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5" /> Ask Genie
              </button>
              <button
                aria-label="Open cart" onClick={() => setCartDrawerOpen(true)}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-stone-200 dark:border-stone-700 hover:border-orange-400 text-sm font-bold cursor-pointer"
              >
                <ShoppingBag className="w-4 h-4 text-orange-600" />
                <span className="hidden sm:inline">Cart</span>
                {cartCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded-full bg-orange-600 text-white text-[11px] leading-none">
                    {cartCount}
                  </span>
                )}
              </button>
              <button
                onClick={() => setDark(!dark)}
                className="p-2 rounded-xl hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                title="Toggle dark mode"
              >
                {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
              <button
                onClick={handleLogout}
                className="inline-flex p-2 rounded-xl hover:bg-stone-100 dark:hover:bg-stone-800 text-stone-500 cursor-pointer"
                title="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </div>
        </header>

        {/* Main Page Content */}
        <main className="flex-1 max-w-7xl w-full mx-auto px-2 sm:px-4 py-4 lg:py-6">
          {tab === 'discover' && (
            <DiscoveryView
              profile={profile}
              searchInputRef={searchInputRef}
              onCartUpdated={setCart}
              onChangeCity={() => setTab('settings')}
              onOpenGenie={() => setTab('genie')}
              onToast={showToast}
            />
          )}
          {tab === 'genie' && (
            <div className="h-[calc(100dvh-10rem)] lg:h-[calc(100dvh-8rem)] min-h-[370px]">
              <GenieChat
                cartBudget={cart?.budget ?? profile.default_budget}
                profile={profile}
                activeOrder={activeOrder}
                onCartUpdated={setCart}
                onNavigateDiscovery={() => setTab('discover')}
              />
            </div>
          )}
          {tab === 'orders' && (
            <OrdersAndTracking onCartUpdated={setCart} onToast={showToast} />
          )}
          {tab === 'groups' && <GroupOrderView onTransfer={cart=>{setCart(cart);setCartDrawerOpen(true)}} profile={profile} onToast={showToast} />}
          {tab === 'settings' && (
            <div className="space-y-4">
              <details className="rounded-xl border p-4"><summary className="cursor-pointer font-semibold">Evaluation results & safety events</summary><EvalAndSecurityDashboard /></details>
              <details className="rounded-xl border p-4"><summary className="cursor-pointer font-semibold">Connect an MCP client</summary><MCPGuideView /></details>
              <button className="lg:hidden text-orange-600 font-semibold" onClick={()=>setTab("groups")}>Group ordering</button>
              <SettingsView profile={profile} onProfileUpdated={handleAuth} onToast={showToast} />
              <button
                onClick={handleLogout}
                className="lg:hidden px-4 py-2.5 rounded-xl border border-stone-300 text-sm font-semibold flex items-center gap-2"
              >
                <LogOut className="w-4 h-4" /> Sign Out
              </button>
            </div>
          )}
        </main>

        {/* Mobile Bottom Cart Bar */}
        {tab !== 'genie' && cart && cart.items.length > 0 && !cartDrawerOpen && (
          <div className="lg:hidden fixed bottom-16 inset-x-3 z-20">
            <button
              onClick={() => setCartDrawerOpen(true)}
              className="w-full py-3 px-4 rounded-2xl bg-orange-600 text-white font-bold text-sm shadow-xl flex items-center justify-between"
            >
              <span>{cartCount} item(s) • ₹{cart.total}</span>
              <span>View Cart →</span>
            </button>
          </div>
        )}

        {/* Mobile Bottom Navigation */}
        <nav className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-white dark:bg-stone-900 border-t border-stone-200 dark:border-stone-800 flex justify-around py-2">
          {[
            { id: 'discover', label: 'Home', icon: Home },
            { id: 'search', label: 'Search', icon: Search },
            { id: 'genie', label: 'Genie AI', icon: Sparkles },
            { id: 'orders', label: 'Orders', icon: Package },
            { id: 'settings', label: 'Profile', icon: UserIcon },
          ].map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  if (item.id === 'search') {
                    setTab('discover');
                    setTimeout(() => searchInputRef.current?.focus(), 100);
                  } else {
                    setTab(item.id as Tab);
                  }
                }}
                className={`flex flex-col items-center gap-0.5 text-[11px] font-semibold ${
                  active ? 'text-orange-600' : 'text-stone-500'
                }`}
              >
                <Icon className="w-5 h-5" />
                {item.label}
              </button>
            );
          })}
          <button
            onClick={() => setTab('groups')}
            className={`hidden ${tab === 'groups' ? 'text-orange-600' : ''}`}
            aria-hidden
          >
            <Users className="w-5 h-5" />
          </button>
        </nav>

        {/* Slide-Over Cart Drawer */}
        {cartDrawerOpen && (
          <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex justify-end">
            <div className="w-full max-w-sm h-full bg-white dark:bg-stone-900 shadow-2xl flex flex-col">
              <div className="flex justify-end p-2 border-b border-stone-100 dark:border-stone-800">
                <button
                  onClick={() => setCartDrawerOpen(false)}
                  className="p-2 rounded-full hover:bg-stone-100 dark:hover:bg-stone-800 cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="flex-1 overflow-hidden">
                <CartSidebar
                  cart={cart}
                  onCartUpdated={setCart}
                  onOrderPlaced={(ord) => {
                    setActiveOrder(ord);
                    setCartDrawerOpen(false);
                    setTab('orders');
                  }}
                  onToast={showToast}
                />
              </div>
            </div>
          </div>
        )}
      </div>

      {toast && (
        <div
          className={`fixed bottom-20 md:bottom-6 left-1/2 -translate-x-1/2 z-50 px-5 py-3 rounded-2xl shadow-xl text-sm font-semibold text-white ${
            toast.type === 'error' ? 'bg-red-600' : 'bg-emerald-600'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}

export default App;

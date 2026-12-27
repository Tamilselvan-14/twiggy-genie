export function getDishImage(dishName: string, cuisine?: string): string {
  const text = `${dishName} ${cuisine || ''}`.toLowerCase();

  if (text.includes('biryani') || text.includes('pulao') || text.includes('rice')) {
    return '/images/food/biryani.jpg';
  }
  if (
    text.includes('dosa') ||
    text.includes('idli') ||
    text.includes('uttapam') ||
    text.includes('vada') ||
    text.includes('south indian')
  ) {
    return '/images/food/dosa.jpg';
  }
  if (
    text.includes('paneer') ||
    text.includes('butter masala') ||
    text.includes('naan') ||
    text.includes('tikka') ||
    text.includes('dal') ||
    text.includes('north indian') ||
    text.includes('curry') ||
    text.includes('kebab')
  ) {
    return '/images/food/paneer.jpg';
  }
  if (
    text.includes('noodle') ||
    text.includes('manchurian') ||
    text.includes('fried rice') ||
    text.includes('momos') ||
    text.includes('chinese') ||
    text.includes('schezwan')
  ) {
    return '/images/food/chinese.jpg';
  }
  if (text.includes('pizza') || text.includes('pasta') || text.includes('italian')) {
    return '/images/food/pizza.jpg';
  }
  if (
    text.includes('burger') ||
    text.includes('fries') ||
    text.includes('sandwich') ||
    text.includes('wrap') ||
    text.includes('fast food')
  ) {
    return '/images/food/burger.jpg';
  }
  if (
    text.includes('gulab') ||
    text.includes('jamun') ||
    text.includes('rasmalai') ||
    text.includes('cake') ||
    text.includes('brownie') ||
    text.includes('ice cream') ||
    text.includes('dessert') ||
    text.includes('sweet')
  ) {
    return '/images/food/dessert.jpg';
  }

  return '/images/food/hero.jpg';
}

export function getRestaurantImage(cuisine: string, name?: string): string {
  return getDishImage(name || '', cuisine);
}

export const CATEGORY_CAROUSEL = [
  { label: 'All', image: '/images/food/hero.jpg', filter: 'All' },
  { label: 'Biryani', image: '/images/food/biryani.jpg', filter: 'Biryani' },
  { label: 'Dosa & Idli', image: '/images/food/dosa.jpg', filter: 'South Indian' },
  { label: 'North Indian', image: '/images/food/paneer.jpg', filter: 'North Indian' },
  { label: 'Chinese', image: '/images/food/chinese.jpg', filter: 'Chinese' },
  { label: 'Healthy', image: '/images/food/hero.jpg', filter: 'Healthy' },
  { label: 'Street Food', image: '/images/food/burger.jpg', filter: 'Street Food' },
  { label: 'Seafood', image: '/images/food/chinese.jpg', filter: 'Seafood' },
  { label: 'Desserts', image: '/images/food/dessert.jpg', filter: 'Desserts' },
];

// Product categories, in the order shown in the app.
// Must match the Category enum in backend/vision/products.py: the backend rejects any other value.
export const CATEGORIES = ['Dairy', 'Vegetables', 'Fruit', 'Meat', 'Drinks', 'Spreads & Sauces', 'Bakery'];

// The color and icon of each category's tile on the Fridge screen. NO_CATEGORY is for items without one
export const NO_CATEGORY = 'none';
export const CATEGORY_STYLES = {
  Dairy: { color: '#2563EB', icon: 'egg-outline' },
  Vegetables: { color: '#16A34A', icon: 'leaf-outline' },
  Fruit: { color: '#EA580C', icon: 'nutrition-outline' },
  Meat: { color: '#B91C1C', icon: 'restaurant-outline' },
  Drinks: { color: '#7C3AED', icon: 'wine-outline' },
  'Spreads & Sauces': { color: '#CA8A04', icon: 'flask-outline' },
  Bakery: { color: '#92400E', icon: 'pizza-outline' },
  [NO_CATEGORY]: { color: '#6B7280', icon: 'help-circle-outline' },
};

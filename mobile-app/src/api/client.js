import Constants from 'expo-constants';

// Every call to the backend goes through this module (SR-88).

const BACKEND_PORT = 8000;

// The computer running `expo start`, as the phone sees it, e.g. "10.0.0.12".
// Expo Go loaded the app from that computer, and the backend runs on the same one, so this
// follows the computer to whatever network it is on (home WiFi, hotspot...) with no config.
function devServerHost() {
  const hostUri = Constants.expoConfig?.hostUri ?? Constants.expoGoConfig?.debuggerHost;
  const host = hostUri?.split(':')[0];
  // With `expo start --tunnel` the host is an Expo tunnel domain, which does not forward port 8000
  if (!host || host.endsWith('.exp.direct')) return null;
  return host;
}

function resolveBaseUrl() {
  // Explicit override (see .env.example), for a tunnel or a deployed server
  if (process.env.EXPO_PUBLIC_API_URL) return process.env.EXPO_PUBLIC_API_URL;
  const host = devServerHost();
  return `http://${host ?? 'localhost'}:${BACKEND_PORT}/api/v1`;
}

export const API_BASE_URL = resolveBaseUrl().replace(/\/+$/, '');

const REQUEST_TIMEOUT_MS = 10000;

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request(path, { method = 'GET', body } = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    const reason = err.name === 'AbortError' ? 'The server did not respond in time' : 'Cannot reach the server';
    throw new ApiError(`${reason} (${API_BASE_URL})`);
  } finally {
    clearTimeout(timeout);
  }

  if (!response.ok) {
    // FastAPI puts the error message in "detail"
    let detail = response.statusText;
    try {
      const data = await response.json();
      if (typeof data.detail === 'string') detail = data.detail;
    } catch {
      // body was not JSON, keep the status text
    }
    throw new ApiError(`Server error ${response.status}: ${detail}`, response.status);
  }

  return response.status === 204 ? null : response.json();
}

// GET /inventory: every item currently in the fridge
export function getInventory() {
  return request('/inventory');
}

// PATCH /inventory/{id}: fix an item. changes may hold added_on ("YYYY-MM-DD"), category and
// quantity; fields left out stay as they are. Returns the updated item.
export function updateInventoryItem(id, changes) {
  return request(`/inventory/${id}`, { method: 'PATCH', body: changes });
}

// GET /fridge/state: last door event, last photo and missing cameras (Settings, SR-95)
// The latest things that happened in the fridge, newest first: [{ id, kind, message, created_at }]
export function getActivity() {
  return request('/activity');
}

export function getFridgeState() {
  return request('/fridge/state');
}

// Shopping list (SR-94)

// GET /shopping-list: items to buy first, then the bought ones
export function getShoppingList() {
  return request('/shopping-list');
}

// POST /shopping-list: add an item the user typed. Fails with status 409 if it is already on the list
export function addShoppingItem(name) {
  return request('/shopping-list', { method: 'POST', body: { name } });
}

// PATCH /shopping-list/{id}: check an item off as bought (or back)
export function setShoppingItemChecked(id, checked) {
  return request(`/shopping-list/${id}`, { method: 'PATCH', body: { checked } });
}

// DELETE /shopping-list/{id}
export function deleteShoppingItem(id) {
  return request(`/shopping-list/${id}`, { method: 'DELETE' });
}

// DELETE /shopping-list/checked: remove every bought item
export function clearBoughtItems() {
  return request('/shopping-list/checked', { method: 'DELETE' });
}

// Favorites and suggestions (SR-129)

// GET /shopping-list/favorites: the starred items, alphabetically: [{ id, name, product_name }]
export function getFavorites() {
  return request('/shopping-list/favorites');
}

// POST /shopping-list/favorites: star an item. Starring one that is already starred returns that favorite
export function addFavorite(name) {
  return request('/shopping-list/favorites', { method: 'POST', body: { name } });
}

// DELETE /shopping-list/favorites/{id}
export function deleteFavorite(id) {
  return request(`/shopping-list/favorites/${id}`, { method: 'DELETE' });
}

// GET /shopping-list/suggestions: products bought at least twice that are not in the fridge or on
// the list, most bought first: [{ name, product_name, name_he, purchases, last_bought_at }]
export function getSuggestions() {
  return request('/shopping-list/suggestions');
}

// Door events and detection corrections (SR-128)

// GET /events/{eventId}: the event's photos, what was detected, what changed and the corrections:
// { event_id, analyzed_at, images: [{ id, camera_id, status, detections: [{ class_name, category, confidence,
//   bbox }] }], detections: [{ product_name, quantity, confidence, camera_ids }], changes: [...], error,
//   corrections: [{ id, kind, detected_product, correct_product, analysis_id, bbox }] }
export function getEvent(eventId) {
  return request(`/events/${encodeURIComponent(eventId)}`);
}

// A camera photo of an event (a JPEG, for <Image>). With boxes: false the detected boxes are not drawn on
// it, for the event screen that draws them itself
export function analysisImageUrl(analysisId, { boxes = true } = {}) {
  return `${API_BASE_URL}/analysis/${analysisId}/image${boxes ? '' : '?boxes=false'}`;
}

function addCorrection(eventId, body) {
  return request(`/events/${encodeURIComponent(eventId)}/corrections`, { method: 'POST', body });
}

// POST /events/{eventId}/corrections: the detected box bbox on photo analysisId is really correctProduct
// (null: not a product). Replaces an earlier correction of the same box. Returns the correction
export function correctBox(eventId, analysisId, bbox, correctProduct) {
  return addCorrection(eventId, { analysis_id: analysisId, bbox, correct_product: correctProduct });
}

// POST /events/{eventId}/corrections: the model missed product on photo analysisId (null: a product that is
// not in the catalog). Returns the correction, or the earlier one of the same product on the photo
export function markMissing(eventId, analysisId, product) {
  return addCorrection(eventId, { kind: 'missing', analysis_id: analysisId, correct_product: product });
}

// POST /events/{eventId}/corrections: detectedProduct is really correctProduct on all the event's photos.
// For a product the photos have no box of
export function correctProduct(eventId, detectedProduct, correctProduct) {
  return addCorrection(eventId, { detected_product: detectedProduct, correct_product: correctProduct });
}

// DELETE /events/{eventId}/corrections/{id}: undo a correction
export function deleteCorrection(eventId, correctionId) {
  return request(`/events/${encodeURIComponent(eventId)}/corrections/${correctionId}`, { method: 'DELETE' });
}

// GET /products: the products the detector knows: [{ name, name_he, category }]
export function getProducts() {
  return request('/products');
}

// GET /inventory/expired: items whose expiration date has passed
export function getExpiredInventory() {
  return request('/inventory/expired');
}

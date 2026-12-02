import Ionicons from '@expo/vector-icons/Ionicons';
import * as Clipboard from 'expo-clipboard';
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Pressable,
  SectionList,
  Share,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import {
  addFavorite,
  addShoppingItem,
  clearBoughtItems,
  deleteFavorite,
  deleteShoppingItem,
  getFavorites,
  getShoppingList,
  getSuggestions,
  setShoppingItemChecked,
} from '../../src/api/client';
import QuickAddRow from '../../src/components/QuickAddRow';
import ShoppingItemRow from '../../src/components/ShoppingItemRow';
import { EmptyState, ErrorState, LoadingState } from '../../src/components/StateViews';
import { useApi } from '../../src/hooks/useApi';
import { colors, spacing } from '../../src/theme';

// How long a message about a background action (an error, or "copied") stays on screen
const FLASH_MS = 4000;

const TABS = [
  { key: 'toBuy', label: 'To buy' },
  { key: 'favorites', label: 'Favorites' },
  { key: 'suggestions', label: 'Suggestions' },
];

// Same order as the server: to buy first (in the order added), then bought
function sortItems(items) {
  return [...items].sort(
    (a, b) => a.checked - b.checked || a.created_at.localeCompare(b.created_at) || a.id - b.id
  );
}

// Same order as the server: alphabetically
function sortFavorites(favorites) {
  return [...favorites].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
}

// What makes two entries the same thing, as the server matches them: the catalog product, or the
// typed name ignoring case. Links a list item to its favorite, and a favorite or suggestion to the list
function itemKey(entry) {
  return entry.product_name ?? entry.name.trim().toLowerCase();
}

// What Share and Copy send: the items still to buy, one per line
function listText(items) {
  return ['Shopping list:', ...items.map((item) => `• ${item.name}`)].join('\n');
}

function suggestionDetail(suggestion) {
  const times = `Bought ${suggestion.purchases} times`;
  return suggestion.name_he ? `${suggestion.name_he} · ${times}` : times;
}

// The tab switcher at the top of the screen
function Tabs({ selected, counts, onSelect }) {
  return (
    <View style={styles.tabs} accessibilityRole="tablist">
      {TABS.map((tab) => {
        const active = tab.key === selected;
        const count = counts[tab.key];
        return (
          <Pressable
            key={tab.key}
            style={[styles.tab, active && styles.tabActive]}
            onPress={() => onSelect(tab.key)}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
          >
            <Text style={[styles.tabText, active && styles.tabTextActive]} numberOfLines={1}>
              {tab.label}
              {count ? ` · ${count}` : ''}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// The Favorites and Suggestions lists, each with its own loading and error states and pull to refresh
function QuickAddList({ api, loadingMessage, keyOf, intro, renderItem, empty }) {
  if (api.loading) return <LoadingState message={loadingMessage} />;
  if (api.error && !api.data) return <ErrorState error={api.error} onRetry={api.reload} />;
  const entries = api.data ?? [];
  return (
    <FlatList
      data={entries}
      keyExtractor={keyOf}
      contentContainerStyle={[styles.list, !entries.length && styles.emptyList]}
      refreshing={api.refreshing}
      onRefresh={api.reload}
      ListHeaderComponent={
        <>
          {api.error && <Text style={styles.banner}>Couldn't refresh: {api.error.message}</Text>}
          {intro && entries.length > 0 && <Text style={styles.intro}>{intro}</Text>}
        </>
      }
      renderItem={renderItem}
      ListEmptyComponent={empty}
    />
  );
}

// Shopping tab (SR-94, SR-129), in three tabs:
//   To buy       the list on the backend: items the user adds, and products added automatically when
//                they run out. The star on an item keeps it in Favorites
//   Favorites    starred items; tapping one adds it to the list
//   Suggestions  products bought at least twice that aren't in the fridge or on the list; tapping one adds it
// The share button sends the items to buy to WhatsApp, a message or the clipboard.
// Check, delete, clear and star show right away and are sent in the background; if the server
// refuses, the data is reloaded from it and an error is shown.
export default function ShoppingScreen() {
  const { data, loading, refreshing, error, reload, setData } = useApi(getShoppingList);
  const favorites = useApi(getFavorites);
  const suggestions = useApi(getSuggestions);
  const [tab, setTab] = useState('toBuy');
  const [text, setText] = useState('');
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState(null);
  // The itemKey of the favorite or suggestion being added to the list
  const [quickAdding, setQuickAdding] = useState(null);
  // { text, error }: a short message under the tabs
  const [flash, setFlash] = useState(null);

  const { reload: reloadFavorites, setData: setFavorites } = favorites;
  const reloadSuggestions = suggestions.reload;

  // Auto-added items and suggestions change after door events, so reload whenever the tab is opened
  useFocusEffect(
    useCallback(() => {
      reload({ silent: true });
      reloadFavorites({ silent: true });
      reloadSuggestions({ silent: true });
    }, [reload, reloadFavorites, reloadSuggestions])
  );

  useEffect(() => {
    if (!flash) return;
    const timer = setTimeout(() => setFlash(null), FLASH_MS);
    return () => clearTimeout(timer);
  }, [flash]);

  const items = useMemo(() => data ?? [], [data]);
  // Items still to buy, by itemKey, so Favorites and Suggestions can show "On the list"
  const toBuyKeys = useMemo(() => new Set(items.filter((item) => !item.checked).map(itemKey)), [items]);
  const favoriteByKey = useMemo(
    () => new Map((favorites.data ?? []).map((favorite) => [itemKey(favorite), favorite])),
    [favorites.data]
  );

  const showError = (message) => setFlash({ text: `Couldn't save: ${message}`, error: true });

  // Show a change right away, send it, and fall back to the server's list if it fails
  const change = async (update, send) => {
    setData((current) => sortItems(update(current ?? [])));
    try {
      await send();
    } catch (err) {
      showError(err.message);
      reload({ silent: true });
    }
  };

  const add = async () => {
    const name = text.trim();
    if (!name || adding) return;
    setAdding(true);
    setAddError(null);
    try {
      const item = await addShoppingItem(name);
      setData((current) => sortItems([...(current ?? []), item]));
      setText('');
    } catch (err) {
      setAddError(err.status === 409 ? `${name} is already on the list` : err.message);
    } finally {
      setAdding(false);
    }
  };

  // Add a favorite or a suggestion to the list
  const quickAdd = async (name, key) => {
    if (quickAdding) return;
    setQuickAdding(key);
    try {
      const item = await addShoppingItem(name);
      setData((current) => sortItems([...(current ?? []), item]));
    } catch (err) {
      // 409: it is on the list already, e.g. added from another phone; the reload shows it
      if (err.status !== 409) showError(err.message);
      reload({ silent: true });
    } finally {
      setQuickAdding(null);
    }
  };

  const toggle = (item) =>
    change(
      (current) => current.map((i) => (i.id === item.id ? { ...i, checked: !i.checked } : i)),
      () => setShoppingItemChecked(item.id, !item.checked)
    );
  const remove = (item) =>
    change((current) => current.filter((i) => i.id !== item.id), () => deleteShoppingItem(item.id));
  const clearBought = () => change((current) => current.filter((i) => !i.checked), clearBoughtItems);

  const unstar = async (favorite) => {
    setFavorites((current) => (current ?? []).filter((f) => f.id !== favorite.id));
    try {
      await deleteFavorite(favorite.id);
    } catch (err) {
      showError(err.message);
      reloadFavorites({ silent: true });
    }
  };

  const toggleStar = async (item) => {
    const key = itemKey(item);
    const favorite = favoriteByKey.get(key);
    if (favorite) {
      // Still being saved: it has no id to delete yet
      if (!favorite.pending) unstar(favorite);
      return;
    }
    const placeholder = { id: `pending-${key}`, name: item.name, product_name: item.product_name, pending: true };
    setFavorites((current) => sortFavorites([...(current ?? []), placeholder]));
    try {
      const saved = await addFavorite(item.name);
      setFavorites((current) => sortFavorites([...(current ?? []).filter((f) => itemKey(f) !== key), saved]));
    } catch (err) {
      showError(err.message);
      reloadFavorites({ silent: true });
    }
  };

  const toBuy = items.filter((item) => !item.checked);
  const bought = items.filter((item) => item.checked);

  const share = () => {
    const message = listText(toBuy);
    Alert.alert('Share the shopping list', `${toBuy.length} ${toBuy.length === 1 ? 'item' : 'items'} to buy`, [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Copy',
        onPress: async () => {
          await Clipboard.setStringAsync(message);
          setFlash({ text: 'The list was copied', error: false });
        },
      },
      {
        // The phone's share sheet: WhatsApp, a text message, email...
        text: 'Share...',
        onPress: () => Share.share({ message }).catch((err) => setFlash({ text: err.message, error: true })),
      },
    ]);
  };

  if (loading) return <LoadingState message="Loading shopping list..." />;
  if (error && !data) return <ErrorState error={error} onRetry={reload} />;

  let content;
  if (tab === 'favorites') {
    content = (
      <QuickAddList
        api={favorites}
        loadingMessage="Loading favorites..."
        keyOf={(favorite) => String(favorite.id)}
        renderItem={({ item: favorite }) => (
          <QuickAddRow
            name={favorite.name}
            onList={toBuyKeys.has(itemKey(favorite))}
            adding={quickAdding === itemKey(favorite)}
            onAdd={() => quickAdd(favorite.name, itemKey(favorite))}
            onUnstar={favorite.pending ? undefined : () => unstar(favorite)}
          />
        )}
        empty={
          <EmptyState
            icon="star-outline"
            title="No favorites yet"
            message="Tap the star on an item in the list to keep it here, then add it again with one tap."
          />
        }
      />
    );
  } else if (tab === 'suggestions') {
    content = (
      <QuickAddList
        api={suggestions}
        loadingMessage="Loading suggestions..."
        keyOf={(suggestion) => suggestion.product_name}
        intro="Products you bought at least twice that aren't in the fridge or on the list."
        renderItem={({ item: suggestion }) => (
          <QuickAddRow
            name={suggestion.name}
            detail={suggestionDetail(suggestion)}
            onList={toBuyKeys.has(suggestion.product_name)}
            adding={quickAdding === suggestion.product_name}
            onAdd={() => quickAdd(suggestion.name, suggestion.product_name)}
          />
        )}
        empty={
          <EmptyState
            icon="bulb-outline"
            title="No suggestions right now"
            message="Products you buy regularly show up here when they're no longer in the fridge."
          />
        }
      />
    );
  } else {
    const sections = [
      toBuy.length > 0 && { key: 'toBuy', title: `To buy · ${toBuy.length}`, data: toBuy },
      bought.length > 0 && { key: 'bought', title: `Bought · ${bought.length}`, data: bought },
    ].filter(Boolean);
    content = (
      <SectionList
        sections={sections}
        keyExtractor={(item) => String(item.id)}
        contentContainerStyle={[styles.list, !sections.length && styles.emptyList]}
        keyboardShouldPersistTaps="handled"
        stickySectionHeadersEnabled={false}
        refreshing={refreshing}
        onRefresh={reload}
        ListHeaderComponent={
          <View style={styles.header}>
            <View style={styles.addRow}>
              <TextInput
                style={styles.input}
                value={text}
                onChangeText={(value) => {
                  setText(value);
                  setAddError(null);
                }}
                placeholder="Add an item, e.g. Bread"
                placeholderTextColor={colors.textMuted}
                returnKeyType="done"
                onSubmitEditing={add}
                maxLength={60}
                editable={!adding}
              />
              <Pressable
                style={[styles.addButton, (!text.trim() || adding) && styles.disabled]}
                onPress={add}
                disabled={!text.trim() || adding}
                accessibilityLabel="Add item"
              >
                {adding ? <ActivityIndicator color="#fff" /> : <Ionicons name="add" size={26} color="#fff" />}
              </Pressable>
            </View>
            {addError && <Text style={styles.addError}>{addError}</Text>}
          </View>
        }
        renderSectionHeader={({ section }) => (
          <View style={styles.sectionHeader}>
            <Text style={styles.sectionTitle}>{section.title}</Text>
            {section.key === 'bought' && (
              <Pressable onPress={clearBought} hitSlop={8}>
                <Text style={styles.clear}>Clear</Text>
              </Pressable>
            )}
          </View>
        )}
        renderItem={({ item }) => (
          <ShoppingItemRow
            item={item}
            favorite={favoriteByKey.has(itemKey(item))}
            onToggle={toggle}
            onStar={toggleStar}
            onDelete={remove}
          />
        )}
        ListEmptyComponent={
          <EmptyState
            icon="cart-outline"
            title="Your shopping list is empty"
            message="Add items above, or from Favorites and Suggestions. Products you buy regularly are added here when they run out."
          />
        }
      />
    );
  }

  return (
    <View style={styles.screen}>
      <View style={styles.top}>
        <View style={styles.topRow}>
          <Tabs
            selected={tab}
            counts={{ toBuy: toBuy.length, favorites: favorites.data?.length }}
            onSelect={(key) => {
              setTab(key);
              if (key === 'suggestions') reloadSuggestions({ silent: true });
            }}
          />
          <Pressable
            style={[styles.shareButton, !toBuy.length && styles.disabled]}
            onPress={share}
            disabled={!toBuy.length}
            hitSlop={8}
            accessibilityLabel="Share the shopping list"
          >
            <Ionicons name="share-outline" size={22} color={colors.primary} />
          </Pressable>
        </View>
        {error && <Text style={styles.banner}>Couldn't refresh: {error.message}</Text>}
        {flash && <Text style={[styles.banner, !flash.error && styles.notice]}>{flash.text}</Text>}
      </View>
      {content}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  top: { gap: spacing.sm, paddingHorizontal: spacing.md, paddingTop: spacing.md },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  tabs: { flex: 1, flexDirection: 'row', padding: 3, borderRadius: 10, backgroundColor: colors.border },
  tab: { flex: 1, alignItems: 'center', paddingVertical: spacing.sm, borderRadius: 8 },
  tabActive: { backgroundColor: colors.surface },
  tabText: { fontSize: 13, fontWeight: '600', color: colors.textMuted },
  tabTextActive: { color: colors.text },
  shareButton: {
    width: 40,
    height: 40,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  list: { padding: spacing.md, gap: spacing.sm },
  emptyList: { flexGrow: 1 },
  header: { gap: spacing.sm },
  intro: { fontSize: 13, color: colors.textMuted },
  banner: {
    padding: spacing.sm,
    borderRadius: 8,
    backgroundColor: '#FEF2F2',
    color: colors.danger,
    fontSize: 13,
  },
  notice: { backgroundColor: '#F0FDF4', color: '#15803D' },
  addRow: { flexDirection: 'row', gap: spacing.sm },
  input: {
    flex: 1,
    height: 48,
    paddingHorizontal: spacing.md,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    fontSize: 16,
    color: colors.text,
  },
  addButton: {
    width: 48,
    height: 48,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.primary,
  },
  disabled: { opacity: 0.45 },
  addError: { fontSize: 13, color: colors.danger },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: spacing.md,
  },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: colors.textMuted },
  clear: { fontSize: 14, fontWeight: '600', color: colors.primary },
});

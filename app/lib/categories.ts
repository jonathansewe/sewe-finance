/**
 * Categories for the whole app: one fetch, shared, plus a label helper.
 *
 * Built-in categories carry a key that each language translates
 * (`categories.food`); custom ones ("Mom") carry the user's own text.
 * `useCategories()` holds the list; screens call `reload()` when they gain
 * focus and after the user creates a category.
 */

import type { TFunction } from 'i18next';
import { useCallback, useState } from 'react';

import { api, type Category } from './api';

export function categoryLabel(category: Category | undefined, t: TFunction): string {
  if (!category) return t('categories.uncategorized');
  return category.key ? t(`categories.${category.key}`) : (category.name ?? '');
}

export function useCategories() {
  const [categories, setCategories] = useState<Category[]>([]);
  const reload = useCallback(async () => {
    try {
      setCategories(await api.categories());
    } catch {
      // Labels fall back to "Uncategorized"; the screen shows its own error.
    }
  }, []);
  const byId = new Map(categories.map((c) => [c.id, c]));
  return { categories, byId, reload };
}

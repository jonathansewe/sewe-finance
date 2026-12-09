/**
 * Choose a category (or make a new one) in a sheet over the screen.
 *
 * Used for one transaction and for "Move N selected to…". Lists built-in
 * categories (translated), the user's own ("Mom"), Uncategorized, and a
 * field to create a new category on the spot (SPEC 7.2).
 */

import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { api, type Category } from '@/lib/api';
import { categoryLabel } from '@/lib/categories';
import { fonts, radius, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

import { Button } from './Button';
import { FormError } from './FormError';
import { TextField } from './TextField';

type Props = {
  visible: boolean;
  title: string;
  categories: Category[];
  current?: string | null;
  onPick: (categoryId: string | null) => void;
  onCreated: () => void;
  onClose: () => void;
};

export function CategoryPicker({ visible, title, categories, current, onPick, onCreated, onClose }: Props) {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const made = await api.createCategory(name.trim());
      setName('');
      onCreated();
      onPick(made.id);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const options: { id: string | null; label: string; color: string | null }[] = [
    ...categories.map((c) => ({ id: c.id, label: categoryLabel(c, t), color: c.color })),
    { id: null, label: t('categories.uncategorized'), color: null },
  ];

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel={t('import.cancel')}>
        <Pressable
          style={[styles.sheet, { backgroundColor: colors.surface, borderColor: colors.line }]}
          onPress={() => {}}
        >
          <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
          <ScrollView style={styles.list} contentContainerStyle={styles.chips}>
            {options.map((o) => {
              const selected = o.id === (current ?? null);
              return (
                <Pressable
                  key={o.id ?? 'none'}
                  onPress={() => onPick(o.id)}
                  accessibilityRole="radio"
                  accessibilityState={{ checked: selected }}
                  testID={`pick-${o.id ?? 'none'}`}
                  style={[styles.chip, { backgroundColor: selected ? colors.accent : colors.chip }]}
                >
                  <View style={[styles.dot, { backgroundColor: o.color ?? colors.muted }]} />
                  <Text style={[styles.chipText, { color: selected ? colors.onAccent : colors.chipText }]}>
                    {o.label}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
          <TextField
            label={t('transactions.newCategory')}
            value={name}
            onChangeText={setName}
            autoCapitalize="words"
            maxLength={40}
            testID="new-category"
          />
          <Button
            label={t('transactions.create')}
            variant="secondary"
            onPress={create}
            busy={busy}
            disabled={!name.trim()}
            testID="create-category"
          />
          <FormError error={error} />
          <Button label={t('import.cancel')} variant="secondary" onPress={onClose} />
        </Pressable>
      </Pressable>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(11,16,35,0.5)',
    justifyContent: 'flex-end',
    alignItems: 'center',
    padding: 12,
  },
  sheet: {
    width: '100%',
    maxWidth: 480,
    maxHeight: '85%',
    borderRadius: radius.card,
    borderWidth: 1,
    padding: 20,
    gap: 12,
  },
  title: { fontFamily: fonts.heading, fontSize: 18 },
  list: { flexGrow: 0 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: {
    minHeight: 40,
    paddingHorizontal: 12,
    borderRadius: 999,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  dot: { width: 8, height: 8, borderRadius: 4 },
  chipText: { fontFamily: fonts.bodySemi, fontSize: size.small },
});

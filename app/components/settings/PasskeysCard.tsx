/**
 * Passkeys (SPEC 6.2 item 3): the list, "Add a passkey" (web only, where the
 * browser can make one) and Remove. Removing the last one is fine: the
 * password and authenticator code still sign you in.
 */

import { useCallback, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { useAuth } from '@/auth/AuthProvider';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { api, type PasskeyInfo } from '@/lib/api';
import { formatDay } from '@/lib/money';
import { passkeysSupported, registerPasskey } from '@/lib/passkeys';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export function PasskeysCard() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const { reloadMe } = useAuth();
  const [items, setItems] = useState<PasskeyInfo[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await api.passkeys());
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, []);
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  async function run(key: string, action: () => Promise<void>) {
    setBusy(key);
    setError(null);
    try {
      await action();
      await load();
      await reloadMe();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card style={styles.card}>
      <Text style={[styles.title, { color: colors.text }]}>{t('settings.passkeys')}</Text>
      {items === null && !error ? (
        <Text style={[styles.small, { color: colors.muted }]}>{t('common.loading')}</Text>
      ) : null}
      {items?.length === 0 ? (
        <Text style={[styles.small, { color: colors.muted }]}>{t('settings.passkeysNone')}</Text>
      ) : null}
      {items?.map((p) => (
        <View key={p.id} style={styles.row} testID="passkey-row">
          <View style={styles.grow}>
            <Text style={[styles.label, { color: colors.text }]}>{p.label}</Text>
            <Text style={[styles.small, { color: colors.muted }]}>
              {t('settings.addedOn', {
                date: formatDay(p.created_at.slice(0, 10), i18n.language, true),
              })}
            </Text>
          </View>
          <View style={styles.action}>
            <Button
              label={t('settings.remove')}
              variant="secondary"
              onPress={() => run(p.id, () => api.removePasskey(p.id))}
              busy={busy === p.id}
              testID={`remove-passkey-${p.id}`}
            />
          </View>
        </View>
      ))}
      {passkeysSupported() ? (
        <Button
          label={t('settings.addPasskey')}
          variant="secondary"
          onPress={() => run('add', () => registerPasskey(t('settings.passkeyDefaultLabel')))}
          busy={busy === 'add'}
          testID="add-passkey"
        />
      ) : (
        <Text style={[styles.small, { color: colors.muted }]}>{t('settings.passkeysWebOnly')}</Text>
      )}
      <FormError error={error} onRetry={load} />
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { padding: 16, gap: 12 },
  title: { fontFamily: fonts.bodySemi, fontSize: 14 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  grow: { flex: 1, gap: 2 },
  action: { minWidth: 110 },
  label: { fontFamily: fonts.bodySemi, fontSize: 14 },
  small: { fontFamily: fonts.body, fontSize: size.small },
});

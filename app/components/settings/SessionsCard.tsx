/**
 * Active sessions (SPEC 6.2 item 4, D-22): every browser or phone signed in
 * to this account, with a Revoke button. Revoking takes effect on that
 * device's very next request. The row for this device is marked and has no
 * button: signing out of it is the "Sign out" button.
 */

import { useCallback, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { Button } from '@/components/Button';
import { api, type SessionInfo } from '@/lib/api';
import { formatDay } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export function SessionsCard() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const [sessions, setSessions] = useState<SessionInfo[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setSessions(await api.sessions());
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

  async function revoke(id: string) {
    setBusyId(id);
    try {
      await api.revokeSession(id);
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Card style={styles.card}>
      <Text style={[styles.title, { color: colors.text }]}>{t('settings.sessions')}</Text>
      {sessions === null && !error ? (
        <Text style={[styles.small, { color: colors.muted }]}>{t('common.loading')}</Text>
      ) : null}
      {sessions?.map((s) => (
        <View key={s.id} style={styles.row} testID={`session-${s.current ? 'current' : 'other'}`}>
          <View style={styles.grow}>
            <Text style={[styles.label, { color: colors.text }]}>
              {s.device}
              {s.current ? ` · ${t('settings.thisDevice')}` : ''}
            </Text>
            <Text style={[styles.small, { color: colors.muted }]}>
              {t('settings.lastSeen', {
                date: formatDay(s.last_seen_at.slice(0, 10), i18n.language, true),
              })}
            </Text>
          </View>
          {s.current ? null : (
            <View style={styles.action}>
              <Button
                label={t('settings.revoke')}
                variant="secondary"
                onPress={() => revoke(s.id)}
                busy={busyId === s.id}
                testID={`revoke-${s.id}`}
              />
            </View>
          )}
        </View>
      ))}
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

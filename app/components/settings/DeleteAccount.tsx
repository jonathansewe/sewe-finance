/**
 * Delete account (SPEC 6.3): erases every row and every receipt photo.
 * Needs the password again; there is no undo, so the sheet says so and the
 * button is the red one. On success the app signs out locally.
 */

import { useState } from 'react';
import { StyleSheet, Text } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useAuth } from '@/auth/AuthProvider';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { Sheet } from '@/components/Sheet';
import { TextField } from '@/components/TextField';
import { api } from '@/lib/api';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export function DeleteAccount() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const { signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  function close() {
    setOpen(false);
    setPassword('');
    setError(null);
  }

  async function erase() {
    setBusy(true);
    setError(null);
    try {
      await api.deleteAccount(password);
      await signOut(); // the server session is gone; this just clears the app
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <>
      <Card style={styles.card}>
        <Text style={[styles.body, { color: colors.muted }]}>{t('settings.deleteBody')}</Text>
        <Button
          label={t('settings.deleteButton')}
          variant="secondary"
          onPress={() => setOpen(true)}
          testID="delete-start"
        />
      </Card>
      <Sheet visible={open} onClose={close} testID="delete-sheet">
        <Text style={[styles.title, { color: colors.text }]}>{t('settings.deleteTitle')}</Text>
        <Text style={[styles.body, { color: colors.muted }]}>{t('settings.deleteConfirm')}</Text>
        <TextField
          label={t('auth.password')}
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoComplete="current-password"
          testID="delete-password"
        />
        <FormError error={error} />
        <Button
          label={t('settings.deleteForever')}
          variant="danger"
          onPress={erase}
          busy={busy}
          disabled={!password}
          testID="delete-confirm"
        />
        <Button label={t('import.cancel')} variant="secondary" onPress={close} disabled={busy} />
      </Sheet>
    </>
  );
}

const styles = StyleSheet.create({
  card: { padding: 16, gap: 12 },
  title: { fontFamily: fonts.heading, fontSize: 20 },
  body: { fontFamily: fonts.body, fontSize: size.small, lineHeight: 20 },
});

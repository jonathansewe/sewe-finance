/**
 * Recovery codes (SPEC 6.2): ten one-time codes for when the authenticator
 * app is lost. Making new ones needs a current authenticator code (a stolen
 * session alone must not be enough) and replaces the old set. The new codes
 * are shown once, here, and not stored in the app.
 */

import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { TextField } from '@/components/TextField';
import { api } from '@/lib/api';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export function RecoveryCard() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const [asking, setAsking] = useState(false);
  const [code, setCode] = useState('');
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function regenerate() {
    setBusy(true);
    setError(null);
    try {
      setCodes((await api.regenerateRecoveryCodes(code.replace(/\s/g, ''))).recovery_codes);
      setAsking(false);
      setCode('');
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card style={styles.card}>
      <Text style={[styles.title, { color: colors.text }]}>{t('settings.recovery')}</Text>
      {codes ? (
        <>
          <Text style={[styles.small, { color: colors.muted }]}>{t('settings.recoveryNew')}</Text>
          <View style={styles.codes} testID="new-recovery-codes">
            {codes.map((c) => (
              <Text key={c} selectable style={[styles.code, { color: colors.text }]}>
                {c}
              </Text>
            ))}
          </View>
          <Button
            label={t('settings.recoverySaved')}
            variant="secondary"
            onPress={() => setCodes(null)}
            testID="recovery-done"
          />
        </>
      ) : asking ? (
        <>
          <Text style={[styles.small, { color: colors.muted }]}>{t('settings.recoveryAsk')}</Text>
          <TextField
            label={t('auth.code')}
            value={code}
            onChangeText={setCode}
            keyboardType="number-pad"
            autoComplete="one-time-code"
            maxLength={7}
            testID="recovery-totp"
          />
          <Button
            label={t('settings.recoveryMake')}
            onPress={regenerate}
            busy={busy}
            disabled={code.replace(/\s/g, '').length < 6}
            testID="recovery-make"
          />
        </>
      ) : (
        <>
          <Text style={[styles.small, { color: colors.muted }]}>{t('settings.recoveryBody')}</Text>
          <Button
            label={t('settings.recoveryNewButton')}
            variant="secondary"
            onPress={() => setAsking(true)}
            testID="recovery-start"
          />
        </>
      )}
      <FormError error={error} />
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { padding: 16, gap: 12 },
  title: { fontFamily: fonts.bodySemi, fontSize: 14 },
  small: { fontFamily: fonts.body, fontSize: size.small },
  codes: { gap: 6 },
  code: { fontFamily: fonts.bodySemi, fontSize: 16, letterSpacing: 1 },
});

/**
 * Settings tab (SPEC 7.6): Appearance (theme, language), Data (import,
 * export everything), Security (sessions, passkeys, two-factor, recovery
 * codes, sign out), AI (what is sent and where), and deleting the account.
 * Theme and language sync to the account through AuthProvider; each
 * Security card loads and shows its own errors, so one failing list never
 * blanks the screen.
 */

import Constants from 'expo-constants';
import { Link, router } from 'expo-router';
import { useState } from 'react';
import { Platform, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useAuth } from '@/auth/AuthProvider';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { Screen } from '@/components/Screen';
import { FormError } from '@/components/FormError';
import { Segmented } from '@/components/Segmented';
import { DeleteAccount } from '@/components/settings/DeleteAccount';
import { PasskeysCard } from '@/components/settings/PasskeysCard';
import { RecoveryCard } from '@/components/settings/RecoveryCard';
import { SessionsCard } from '@/components/settings/SessionsCard';
import { api, ApiError } from '@/lib/api';
import { isLanguage, type Language, LANGUAGES, setLanguage } from '@/i18n';
import type { ThemePreference } from '@/theme/resolveTheme';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const THEME_OPTIONS: ThemePreference[] = ['system', 'dark', 'light'];

export default function SettingsScreen() {
  const { t, i18n } = useTranslation();
  const { colors, preference, setPreference } = useTheme();
  const { me, signOut } = useAuth();
  const language: Language = isLanguage(i18n.language) ? i18n.language : 'en';
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<unknown>(null);

  async function exportAll() {
    if (Platform.OS !== 'web') {
      setExportError(new ApiError(0, 'export_web_only', ''));
      return;
    }
    setExporting(true);
    setExportError(null);
    try {
      const blob = await api.exportEverything();
      // Hand the file to the browser as a download, then free the memory.
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'sewe-export.zip';
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setExportError(e);
    } finally {
      setExporting(false);
    }
  }

  return (
    <Screen title={t('titles.settings')}>
      <Text style={[styles.section, { color: colors.muted }]}>{t('settings.appearance')}</Text>
      <Card style={styles.card}>
        <View style={styles.field}>
          <Text style={[styles.label, { color: colors.text }]}>{t('settings.theme')}</Text>
          <Segmented
            testID="theme-picker"
            value={preference}
            onChange={setPreference}
            options={THEME_OPTIONS.map((value) => ({ value, label: t(`theme.${value}`) }))}
          />
        </View>
        <View style={styles.field}>
          <Text style={[styles.label, { color: colors.text }]}>{t('settings.language')}</Text>
          <Segmented
            testID="language-picker"
            value={language}
            onChange={setLanguage}
            options={LANGUAGES.map((value) => ({ value, label: t(`languages.${value}`) }))}
          />
        </View>
      </Card>
      <Text style={[styles.section, { color: colors.muted }]}>{t('settings.data')}</Text>
      <Card style={styles.card}>
        <Text style={[styles.value, { color: colors.muted }]}>{t('settings.dataBody')}</Text>
        <Button
          label={t('settings.importStatement')}
          variant="secondary"
          onPress={() => router.push('/import')}
          testID="settings-import"
        />
        <Button
          label={t('settings.exportAll')}
          variant="secondary"
          onPress={exportAll}
          busy={exporting}
          testID="export-all"
        />
        <FormError error={exportError} onRetry={exportAll} />
      </Card>
      <Text style={[styles.section, { color: colors.muted }]}>{t('settings.security')}</Text>
      <Card style={styles.card}>
        {me && (
          <Text style={[styles.label, { color: colors.text }]}>
            {t('settings.signedInAs', { email: me.email })}
          </Text>
        )}
        <Text style={[styles.value, { color: colors.muted }]}>{t('settings.twoFactorOn')}</Text>
        <Button label={t('settings.signOut')} variant="secondary" onPress={signOut} testID="sign-out" />
      </Card>
      <SessionsCard />
      <PasskeysCard />
      <RecoveryCard />
      <Text style={[styles.section, { color: colors.muted }]}>{t('settings.ai')}</Text>
      <Card style={styles.card}>
        <Text style={[styles.label, { color: colors.text }]}>{t('settings.aiProvider')}</Text>
        <Text style={[styles.value, { color: colors.muted }]}>{t('settings.aiByoKey')}</Text>
        <Text style={[styles.value, { color: colors.muted }]} testID="ai-privacy">
          {t('settings.aiPrivacy')}
        </Text>
      </Card>
      <Text style={[styles.section, { color: colors.muted }]}>{t('settings.danger')}</Text>
      <DeleteAccount />
      <Link href="/privacy" style={[styles.privacy, { color: colors.accentText }]} testID="privacy-link">
        {t('settings.privacyLink')}
      </Link>
      <Text style={[styles.version, { color: colors.muted }]}>
        {t('settings.version', { version: Constants.expoConfig?.version ?? '0.0.0' })}
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  section: { fontFamily: fonts.bodyBold, fontSize: size.tiny, letterSpacing: 0.6, marginTop: 2 },
  card: { padding: 16, gap: 16 },
  field: { gap: 8 },
  label: { fontFamily: fonts.bodySemi, fontSize: 14 },
  value: { fontFamily: fonts.body, fontSize: size.small },
  privacy: { fontFamily: fonts.bodySemi, fontSize: size.small, textAlign: 'center', paddingVertical: 4 },
  version: { fontFamily: fonts.body, fontSize: 11, textAlign: 'center' },
});

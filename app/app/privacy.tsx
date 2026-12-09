/**
 * Privacy policy (SPEC 10 M9). A public route (outside the auth groups) so
 * it can be read before signing up. Every sentence is a translation key and
 * states only what the code does; if behavior changes, change the text in
 * the same commit.
 */

import { Link } from 'expo-router';
import { StyleSheet, Text } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Card } from '@/components/Card';
import { Screen } from '@/components/Screen';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const SECTIONS = [1, 2, 3, 4, 5, 6, 7, 8] as const;

export default function PrivacyScreen() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  return (
    <Screen title={t('privacyPolicy.title')}>
      <Text style={[styles.muted, { color: colors.muted }]}>{t('privacyPolicy.updated')}</Text>
      {SECTIONS.map((n) => (
        <Card key={n} style={styles.card}>
          <Text style={[styles.heading, { color: colors.text }]}>{t(`privacyPolicy.s${n}h`)}</Text>
          <Text style={[styles.body, { color: colors.text }]}>{t(`privacyPolicy.s${n}p`)}</Text>
        </Card>
      ))}
      <Link href="/" style={[styles.back, { color: colors.accentText }]}>
        {t('privacyPolicy.back')}
      </Link>
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: { padding: 16, gap: 8 },
  heading: { fontFamily: fonts.bodySemi, fontSize: 15 },
  body: { fontFamily: fonts.body, fontSize: size.small, lineHeight: 21 },
  muted: { fontFamily: fonts.body, fontSize: size.small },
  back: {
    fontFamily: fonts.bodySemi,
    fontSize: size.small,
    textAlign: 'center',
    paddingVertical: 8,
  },
});

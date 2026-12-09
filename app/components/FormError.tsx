/**
 * Shows an API error as a translated sentence, or nothing.
 *
 * The API sends stable codes (`invalid_credentials`, `rate_limited`, ...);
 * each has a key under `errors.` in en/fr/es.json. Unknown codes fall back
 * to a generic message. `accessibilityLiveRegion` makes screen readers
 * announce the error when it appears.
 */

import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { ApiError } from '@/lib/api';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export function errorKey(error: unknown): string {
  return error instanceof ApiError ? `errors.${error.code}` : 'errors.unknown';
}

/** Worth offering "Try again": the network failed, the server broke, or we don't know why. */
function retryable(error: unknown): boolean {
  return !(error instanceof ApiError) || error.status === 0 || error.status >= 500 || error.code === 'unknown';
}

export function FormError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation();
  const { colors } = useTheme();
  if (!error) return null;
  const message = (
    <Text
      testID="form-error"
      accessibilityLiveRegion="polite"
      style={[styles.text, { color: colors.danger }]}
    >
      {t(errorKey(error), {
        defaultValue: t('errors.unknown'),
        // e.g. {{row}} in "Row {{row}} couldn't be read" (statement imports).
        ...(error instanceof ApiError ? error.details : {}),
      })}
    </Text>
  );
  if (!onRetry || !retryable(error)) return message;
  return (
    <View style={styles.row}>
      {message}
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('common.retry')}
        testID="retry"
        onPress={onRetry}
        style={styles.retry}
      >
        <Text style={[styles.text, { color: colors.accentText }]}>{t('common.retry')}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  text: { fontFamily: fonts.bodySemi, fontSize: size.small },
  row: { gap: 4 },
  retry: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
});

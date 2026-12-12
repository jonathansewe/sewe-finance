/**
 * A bottom sheet over the screen: a dimmed backdrop and a card.
 *
 * Questions that follow an action ("Apply to all from this merchant?") and
 * pickers go here, so they show up where the user is looking, however far
 * down the list they scrolled. Tapping the backdrop closes it.
 */

import type { ReactNode } from 'react';
import { Modal, Pressable, StyleSheet } from 'react-native';
import { useTranslation } from 'react-i18next';

import { radius } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Props = { visible: boolean; onClose: () => void; children: ReactNode; testID?: string };

export function Sheet({ visible, onClose, children, testID }: Props) {
  const { t } = useTranslation();
  const { colors } = useTheme();
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <Pressable
        style={styles.backdrop}
        onPress={onClose}
        accessibilityRole="button"
        accessibilityLabel={t('import.cancel')}
      >
        {/* Taps inside the card must not close it. */}
        <Pressable
          testID={testID}
          style={[styles.sheet, { backgroundColor: colors.surface, borderColor: colors.line }]}
          onPress={() => {}}
          accessible={false}
        >
          {children}
        </Pressable>
      </Pressable>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(11,16,35,0.6)',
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
});

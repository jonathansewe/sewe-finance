/**
 * AI Chat tab (SPEC 7.5): ask about your own money in plain words.
 *
 * The server does the math: it runs the same report functions as the Reports
 * screen, and only shows an answer whose figures it could verify. This screen
 * sends the question, shows which lookups are running while the stream
 * arrives, then the verified answer. If the server could not verify a number
 * it sends "unverified", and we say so and point to Reports. Nothing here
 * computes or reformats money.
 */

import { router, useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { TextField } from '@/components/TextField';
import { api, ApiError, type ChatEvent, type ChatMessage, streamChat } from '@/lib/api';
import { fonts, radius, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const SUGGESTIONS = ['spentThisMonth', 'topMerchants', 'subscriptions', 'trend'] as const;
const TOOL_NAMES = new Set([
  'get_period_summary',
  'get_spending_by_category',
  'get_trend',
  'get_top_merchants',
  'get_subscriptions',
  'get_category_list',
]);

type Bubble = {
  key: string;
  role: 'user' | 'assistant';
  text: string;
  unverified?: boolean;
};

function fromHistory(items: ChatMessage[]): Bubble[] {
  return items.map((m) => ({
    key: m.id,
    role: m.role,
    text: m.content,
    unverified: m.status === 'unverified',
  }));
}

export default function ChatScreen() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [lookup, setLookup] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const sequence = useRef(0); // keys for bubbles made on this screen

  useFocusEffect(
    useCallback(() => {
      let active = true;
      setError(null);
      api
        .chatHistory()
        .then((h) => active && setBubbles(fromHistory(h.items)))
        .catch((e: unknown) => active && setError(e));
      return () => {
        active = false;
      };
    }, []),
  );

  async function ask(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    setDraft('');
    setError(null);
    setBusy(true);
    setLookup(null);
    const next = () => `local-${(sequence.current += 1)}`;
    const mine: Bubble = { key: next(), role: 'user', text };
    setBubbles((list) => [...list, mine]);
    // The question was not answered (AI down, daily limit): the server kept
    // nothing, so take it back out of the list and give the text back.
    const takeBack = () => {
      setBubbles((list) => list.filter((b) => b.key !== mine.key));
      setDraft(text);
    };
    const onEvent = (event: ChatEvent) => {
      if (event.type === 'tool') setLookup(event.name);
      else if (event.type === 'answer')
        setBubbles((list) => [...list, { key: next(), role: 'assistant', text: event.text }]);
      else if (event.type === 'unverified')
        setBubbles((list) => [
          ...list,
          { key: next(), role: 'assistant', text: '', unverified: true },
        ]);
      else if (event.type === 'error') {
        setError(new ApiError(502, event.code, ''));
        takeBack();
      }
    };
    try {
      await streamChat(text, onEvent);
    } catch (e) {
      setError(e);
      takeBack();
    } finally {
      setBusy(false);
      setLookup(null);
    }
  }

  async function clear() {
    try {
      await api.clearChat();
      setBubbles([]);
      setError(null);
    } catch (e) {
      setError(e);
    }
  }

  const muted = { color: colors.muted };
  return (
    <Screen title={t('titles.chat')} stickToBottom>
      {bubbles.length === 0 && !busy ? (
        <Card>
          <Text style={[styles.cardTitle, { color: colors.text }]}>{t('chat.emptyTitle')}</Text>
          <Text style={[styles.body, muted]}>{t('chat.emptyBody')}</Text>
        </Card>
      ) : null}

      {bubbles.map((b) => {
        const mine = b.role === 'user';
        return (
          <View
            key={b.key}
            testID={`bubble-${b.role}`}
            style={[
              styles.bubble,
              mine
                ? { alignSelf: 'flex-end', backgroundColor: colors.accent }
                : {
                    alignSelf: 'flex-start',
                    backgroundColor: colors.surface,
                    borderColor: colors.line,
                  },
              !mine && styles.bordered,
            ]}
          >
            <Text style={[styles.body, { color: mine ? colors.onAccent : colors.text }]}>
              {b.unverified ? t('chat.unverified') : b.text}
            </Text>
            {b.unverified ? (
              <Pressable
                accessibilityRole="link"
                accessibilityLabel={t('chat.openReports')}
                onPress={() => router.navigate('/reports')}
                style={styles.link}
              >
                <Text style={[styles.body, { color: colors.accentText }]}>
                  {t('chat.openReports')}
                </Text>
              </Pressable>
            ) : null}
          </View>
        );
      })}

      {busy ? (
        <Text testID="chat-busy" accessibilityLiveRegion="polite" style={[styles.body, muted]}>
          {lookup && TOOL_NAMES.has(lookup) ? t(`chat.tool.${lookup}`) : t('chat.thinking')}
        </Text>
      ) : null}
      <FormError error={error} />

      {bubbles.length === 0 ? (
        <View style={styles.chips}>
          {SUGGESTIONS.map((key) => (
            <Pressable
              key={key}
              accessibilityRole="button"
              accessibilityLabel={t(`chat.suggest.${key}`)}
              testID={`suggest-${key}`}
              onPress={() => ask(t(`chat.suggest.${key}`))}
              disabled={busy}
              style={[styles.chip, { backgroundColor: colors.chip }]}
            >
              <Text style={[styles.chipText, { color: colors.chipText }]}>
                {t(`chat.suggest.${key}`)}
              </Text>
            </Pressable>
          ))}
        </View>
      ) : null}

      <Card>
        <TextField
          label={t('chat.inputLabel')}
          value={draft}
          onChangeText={setDraft}
          maxLength={500}
          autoCapitalize="sentences"
          autoCorrect
          returnKeyType="send"
          onSubmitEditing={() => ask(draft)}
          testID="chat-input"
        />
        <Button
          label={t('chat.send')}
          onPress={() => ask(draft)}
          busy={busy}
          disabled={!draft.trim()}
          testID="chat-send"
        />
        {bubbles.length > 0 ? (
          <Button
            label={t('chat.clear')}
            variant="secondary"
            onPress={clear}
            disabled={busy}
            testID="chat-clear"
          />
        ) : null}
        <Text style={[styles.small, muted]}>{t('chat.notice')}</Text>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  cardTitle: { fontFamily: fonts.heading, fontSize: 20 },
  body: { fontFamily: fonts.body, fontSize: 15, lineHeight: 22 },
  small: { fontFamily: fonts.body, fontSize: size.tiny },
  bubble: {
    maxWidth: '88%',
    borderRadius: radius.cardSmall,
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  bordered: { borderWidth: 1 },
  link: { minHeight: 44, justifyContent: 'center' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    minHeight: 44,
    borderRadius: radius.pill,
    paddingHorizontal: 16,
    justifyContent: 'center',
  },
  chipText: { fontFamily: fonts.bodySemi, fontSize: size.small },
});

import Ionicons from "@expo/vector-icons/Ionicons";
import { highlightInk, highlightArabic } from "../src/ui/tokens";
import { ThemePicker } from "../src/ui/theme-picker";
import { ContentsPanel } from "../src/ui/contents-panel";
import { WordSelection, wordBounds } from "../src/ui/word-selection";
import React, {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  View,
  useWindowDimensions,
  Text,
  FlatList,
  Pressable,
  Share,
  TextInput,
  Alert,
  Image,
  ActivityIndicator,
} from "react-native";
import { useLocalSearchParams, router } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import * as Clipboard from "expo-clipboard";
import {
  ArabicFontControls,
  arabicTypography,
  keepMarks,
  showArabic,
  useArabicFonts,
} from "../src/ui/arabic-typography";
import { arabicDigits } from "../src/content/quran";
import { bookImage, getBook } from "../src/content/load";
import { Block, Span, TextBook } from "../src/content/types";
import { PageReader } from "../src/ui/page-reader";
import { useStore, usePalette, Mark } from "../src/ui/store";
import { Label, Sheet, Button } from "../src/ui/common";
import { es } from "../src/i18n/es";
type Row = { block: Block; section: string; absoluteIndex: number };
type Selection = { blockId: string; start: number; end: number };
const emptyMarks: Mark[] = [];
const keyOf = (r: Row) => r.block.id;
const viewabilityConfig = { itemVisiblePercentThreshold: 12 };
const colors = [
  "#F2D856",
  "#ED9990",
  "#91C5EC",
  "#ECB06E",
  "#A6CB90",
  "#E9A9C8",
];
// Arabic the converter could not recover as text keeps the manuscript's own PNG
// (black ink on transparency), tinted like Arabic text and scaled to the font.
function ManuscriptImage({
  bookId,
  name,
  size,
  fontSize,
  color,
  inline,
}: {
  bookId: string;
  name: string;
  size?: [number, number];
  fontSize: number;
  color: string;
  inline?: boolean;
}) {
  const { width: screen } = useWindowDimensions();
  const p = usePalette();
  const source = bookImage(bookId, name);
  if (!source || !size) return null;
  const [w, h] = size;
  // ~51 px is one line of Arabic in these PNGs.
  const original = /\.jpe?g$/.test(name);
  const scale = original ? fontSize / 54 : (fontSize * 1.7) / 51;
  if (inline) {
    // iOS fills an inline attachment's transparent pixels when tinted, so inline
    // images keep their black ink (on a light chip in dark themes) and are
    // capped at one line so they never overlap the surrounding lines.
    const height = Math.min(h * scale, fontSize * 1.6);
    return (
      <Image
        source={source}
        accessibilityLabel={es.arabic}
        resizeMode="contain"
        style={{
          width: (height * w) / h,
          height,
          ...(p.dark ? { backgroundColor: "#F3E9D6", borderRadius: 4 } : {}),
        }}
      />
    );
  }
  const width = Math.min(w * scale, screen - 50);
  return (
    <Image
      source={source}
      accessibilityLabel={es.arabic}
      resizeMode="contain"
      style={{
        width,
        height: (width * h) / w,
        tintColor: original ? undefined : color,
        alignSelf: "center",
        marginVertical: 20,
      }}
    />
  );
}
const blockText = (b: Block) =>
  "spans" in b
    ? b.spans.map((s) => s.text).join("")
    : "text" in b
      ? b.text
      : "";
const BlockView = memo(function BlockView({
  row,
  bookId,
  fontSize,
  font,
  arabicFont,
  arabicSize,
  color,
  muted,
  selection,
  marks,
  onWord,
  onSelect,
  onMove,
  onDrag,
  testMove,
}: {
  row: Row;
  bookId: string;
  fontSize: number;
  font: string;
  arabicFont?: string;
  arabicSize?: number;
  color: string;
  muted: string;
  selection?: Selection;
  marks: Mark[];
  onWord: (id: string, start: number, end: number) => void;
  onSelect: (id: string, start: number, end: number) => void;
  onMove: (edge: "start" | "end", start: number, end: number) => void;
  onDrag: (active: boolean) => void;
  testMove?: boolean;
}) {
  const p = usePalette();
  const b = row.block;
  const pieces = useMemo(() => {
    if (!("spans" in b)) return [];
    let offset = 0;
    const tokens: { text: string; start: number; end: number; span: Span }[] =
      [];
    for (const span of b.spans) {
      for (const part of (span.t === "arabic"
        ? [showArabic(span.text)]
        : span.text.match(/\S+\s*|\s+/gu)) ?? []) {
        tokens.push({
          text: part,
          start: offset,
          end: offset + part.length,
          span,
        });
        offset += part.length;
      }
    }
    // Visible token boundaries and metrics never depend on selection state.
    return tokens.map((t) => {
      const { start, end } = t;
      const mark = marks
        .filter(
          (m) => m.kind === "highlight" && m.start < end && m.end > start,
        )
        .at(-1);
      const image =
        t.span.t === "arabic" && t.span.image ? t.span : undefined;
      return {
        text: t.text,
        start,
        end,
        inline: image?.image ? (
          <ManuscriptImage
            bookId={bookId}
            name={image.image}
            size={image.imageSize}
            fontSize={fontSize}
            color={p.arabic}
            inline
          />
        ) : undefined,
        style: {
          ...(t.span.t === "arabic" ? { fontSize: fontSize * 1.15 } : {}),
          fontFamily:
            t.span.t === "arabic"
              ? "Amiri_400Regular"
              : `${font.startsWith("Libre") ? "LibreBaskerville" : "EBGaramond"}_${t.span.t === "bold" || mark?.bold ? "700Bold" : "400Regular"}${t.span.t === "italic" || mark?.italic || b.type === "note" ? "_Italic" : ""}`,
          color: mark
            ? t.span.t === "arabic"
              ? highlightArabic
              : highlightInk
            : t.span.t === "arabic"
              ? p.arabic
              : color,
          writingDirection:
            t.span.t === "arabic" ? ("rtl" as const) : ("auto" as const),
          backgroundColor: mark?.color,
        },
      };
    });
  }, [b, bookId, color, font, fontSize, marks, p]);
  if (b.type === "pageBreak")
    return (
      <View
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 15,
          marginVertical: 15,
        }}
      >
        <View
          style={{ height: 1, backgroundColor: muted, opacity: 0.3, flex: 1 }}
        />
        <Label
          style={{
            borderWidth: 1,
            borderColor: muted,
            borderRadius: 5,
            fontSize: 12,
            paddingHorizontal: 7,
            paddingVertical: 3,
            color: muted,
          }}
        >
          {b.page}
        </Label>
      </View>
    );
  if (b.type === "heading")
    return (
      <Text
        style={{
          fontFamily: "EBGaramond_600SemiBold",
          fontSize: fontSize + 8,
          color,
          textAlign: "center",
          marginTop: 25,
          marginBottom: 25,
        }}
      >
        {b.text}
      </Text>
    );
  if (b.type === "pageImage")
    return (
      <ManuscriptImage
        bookId={bookId}
        name={b.image}
        size={b.imageSize}
        fontSize={fontSize}
        color={p.arabic}
      />
    );
  if (b.type === "arabic" && b.image)
    return (
      <ManuscriptImage
        bookId={bookId}
        name={b.image}
        size={b.imageSize}
        fontSize={fontSize}
        color={p.arabic}
      />
    );
  if (b.type === "arabic")
    return (
      <Text
        selectable={arabicSize ? true : undefined}
        style={{
          fontFamily: arabicFont ?? "Amiri_400Regular",
          fontSize: arabicSize ?? fontSize + 5,
          lineHeight: arabicSize ? arabicSize * 2.1 : undefined,
          color: p.arabic,
          writingDirection: "rtl",
          textAlign: "center",
          marginVertical: arabicSize ? 6 : 20,
        }}
      >
        {b.verse ? keepMarks(b.text) : showArabic(b.text) || es.arabic}
        {b.verse ? (
          <Text style={{ color: p.accent }}>{`\u00A0\u06DD${arabicDigits(b.verse)}`}</Text>
        ) : null}
      </Text>
    );
  return (
    <View style={{ marginBottom: 22 }}>
      <WordSelection
        pieces={pieces}
        fontSize={fontSize}
        font={font}
        color={color}
        start={selection?.start}
        end={selection?.end}
        onMove={onMove}
        onDrag={onDrag}
        onWord={(start, end) => onWord(b.id, start, end)}
        onSelect={(start, end) => onSelect(b.id, start, end)}
        testMove={testMove}
      />
      {marks.some((m) => m.kind === "note") && (
        <Pressable
          onPress={() => {
            const note = marks.find((m) => m.kind === "note");
            if (note) Alert.alert(es.note, note.note);
          }}
          style={{ alignSelf: "flex-end", padding: 5 }}
        >
          <Ionicons
            accessible={false}
            accessibilityElementsHidden
            importantForAccessibility="no-hide-descendants"
            name="create-outline"
            size={18}
            color={muted}
          />
        </Pressable>
      )}
    </View>
  );
});
export default function Reader() {
  const params = useLocalSearchParams<{
    book?: string;
    block?: string;
    page?: string;
    dev?: string;
  }>();
  const book = getBook(params.book ?? "muestra");
  // A changed route is a new reading destination, even when Router reuses the screen.
  const key = `${book.id}:${params.block}:${params.page}`;
  if (book.kind !== "pages" &&
      (book.id === "yawshan-al-kabir" || book.id === "yasin-yawshan-caligrafia")) {
    return <YawshanReader key={key} book={book} params={params} />;
  }
  return book.kind === "pages" ? (
    <PageReader key={key} book={book} block={params.block} page={params.page} />
  ) : (
    <ReaderContent key={key} book={book} params={params} />
  );
}
type ReaderProps = {
  book: TextBook;
  params: { block?: string; page?: string; dev?: string };
};

function YawshanReader(props: ReaderProps) {
  const p = usePalette();
  const [loaded, error] = useArabicFonts();
  if (!loaded && !error)
    return <ActivityIndicator style={{ flex: 1, backgroundColor: p.bg }} />;
  return <ReaderContent {...props} yawshan arabicFontsLoaded={loaded} />;
}

function ReaderContent({
  book,
  params,
  yawshan,
  arabicFontsLoaded,
}: ReaderProps & { yawshan?: boolean; arabicFontsLoaded?: boolean }) {
  const { settings, update, marks, putMark, deleteMark, readProgress, saveProgress } =
      useStore(),
    p = usePalette(),
    insets = useSafeAreaInsets();
  const { height: viewportHeight } = useWindowDimensions();
  const rows = useMemo<Row[]>(
      () =>
        book.sections
          .flatMap((s) =>
            s.blocks.map((block) => ({ block, section: s.title })),
          )
          .map((row, absoluteIndex) => ({ ...row, absoluteIndex })),
      [book],
    );
  // Resolve before the first FlatList mounts: no measurement or startup timer.
  const [window, setWindow] = useState(() => {
    const saved = readProgress(book.id);
    const id = params.block ?? (params.page ? undefined : saved?.blockId);
    const index = id ? rows.findIndex((r) => r.block.id === id) : -1;
    const legacyPage = book.id === "yasin-yawshan-caligrafia"
      ? /^page-(\d+)$/.exec(id ?? "")?.[1]
      : undefined;
    const page = params.page ?? legacyPage;
    const pageIndex = page ? rows.findIndex((r) => r.block.page >= Number(page)) : -1;
    return { start: Math.max(0, index >= 0 ? index : pageIndex), generation: 0 };
  });
  const windowRows = useMemo(
    () => rows.slice(window.start),
    [rows, window.start],
  );
  const prependArmed = useRef(false);
  const list = useRef<FlatList<Row>>(null);
  const [dragging, setDragging] = useState(false),
    [themes, setThemes] = useState(false),
    [pinching, setPinching] = useState(false),
    [previewScale, setPreviewScale] = useState(1),
    [pinchReport, setPinchReport] = useState(""),
    [visible, setVisible] = useState(window.start),
    [selection, setSelection] = useState<Selection>(),
    [toc, setToc] = useState(false),
    [colorMode, setColorMode] = useState(false),
    [noteOpen, setNoteOpen] = useState(false),
    [note, setNote] = useState(""),
    [notice, setNotice] = useState("");
  const touchKept = useRef(false);
  const anchor = useRef(window.start),
    size = useRef(settings.fontSize),
    currentSize = useRef(settings.fontSize),
    pinchAnchor = useRef(0),
    activePinch = useRef(false),
    pendingAnchor = useRef<number | null>(null),
    lastScroll = useRef(0),
    finalSize = useRef(settings.fontSize);
  useEffect(() => {
    currentSize.current = settings.fontSize;
  }, [settings.fontSize]);
  const scrollTo = useCallback(
    (index: number) => {
      if (activePinch.current) return;
      const i = Math.max(0, Math.min(rows.length - 1, index));
      anchor.current = i;
      pendingAnchor.current = null;
      prependArmed.current = false;
      lastScroll.current = 0;
      setVisible(i);
      setSelection(undefined);
      // Remount only for explicit jumps, never for prepending. This resets native
      // offsets and VirtualizedList measurement caches together, before painting.
      setWindow((w) => ({ start: i, generation: w.generation + 1 }));
    },
    [rows.length],
  );
  const prepend = useCallback(() => {
    if (
      !prependArmed.current ||
      activePinch.current ||
      pendingAnchor.current !== null
    )
      return;
    // Ignore mount/layout callbacks: only a user drag may expand the window.
    // Keep the list key and block keys stable so native position maintenance works.
    prependArmed.current = false;
    setWindow((w) =>
      w.start === 0 ? w : { ...w, start: Math.max(0, w.start - 40) },
    );
  }, []);
  useEffect(() => {
    const timer = setTimeout(() => {
      if (!__DEV__ || !params.dev) return;
      const target = Math.max(
        0,
        rows.findIndex((r) => r.block.id === params.block),
      );
      const row = rows.slice(target).find((r) => r.block.type === "paragraph");
      if (params.dev === "dark") update({ theme: 3 });
      if (params.dev === "paper") update({ theme: 2, fontSize: 23 });
      if (params.dev === "galaxy") update({ theme: 4, fontSize: 23 });
      if (params.dev === "themes") {
        update({ theme: 2 });
        setThemes(true);
      }
      if (params.dev === "light") update({ theme: 0, fontSize: 23 });
      if (params.dev === "arabic") update({ fontSize: 23 });
      if (params.dev === "large") update({ fontSize: 34 });
      if (["toc", "index", "index-marks"].includes(params.dev)) setToc(true);
      if (params.dev === "note" && row) {
        setSelection({
          blockId: row.block.id,
          ...wordBounds(blockText(row.block), 0, 30),
        });
        setNoteOpen(true);
      }
      if (params.dev === "persist" && row) {
        for (const kind of ["bookmark", "highlight", "note"] as const)
          putMark({
            id: `dev-${kind}`,
            kind,
            bookId: book.id,
            blockId: row.block.id,
            ...wordBounds(blockText(row.block), 0, 23),
            color: colors[0],
            bold: true,
            italic: false,
            text: blockText(row.block).slice(
              0,
              wordBounds(blockText(row.block), 0, 23).end,
            ),
            note: kind === "note" ? es.notePlaceholder : undefined,
            page: row.block.page,
          });
      }
      if (["arabic", "selection", "colors"].includes(params.dev))
        update({ theme: 2 });
      if (
        row &&
        [
          "selection",
          "colors",
          "handles",
          "layout-on",
          "layout-cycle",
        ].includes(params.dev)
      ) {
        setSelection({
          blockId: row.block.id,
          ...wordBounds(blockText(row.block), 0, 25),
        });
        setColorMode(params.dev === "colors");
      }
    }, 100);
    const scroll =
      __DEV__ && params.dev === "bars-scroll"
        ? setTimeout(
            () =>
              list.current?.scrollToOffset({ offset: 320, animated: false }),
            1500,
          )
        : undefined;
    const clear =
      __DEV__ && params.dev === "layout-cycle"
        ? setTimeout(() => setSelection(undefined), 18000)
        : undefined;
    return () => {
      clearTimeout(timer);
      clearTimeout(clear);
      clearTimeout(scroll);
    };
  }, [params.dev, params.block, rows, update, putMark, book.id]);
  useEffect(() => {
    if (notice) {
      const t = setTimeout(() => setNotice(""), 2000);
      return () => clearTimeout(t);
    }
  }, [notice]);
  const onViewable = useCallback(
    ({
      viewableItems,
    }: {
      viewableItems: { isViewable: boolean; index?: number; item: Row }[];
    }) => {
      const item = viewableItems.find((v) => v.isViewable);
      if (
        item?.index != null &&
        !activePinch.current &&
        pendingAnchor.current === null
      ) {
        anchor.current = item.item.absoluteIndex;
        setVisible(item.item.absoluteIndex);
        saveProgress(book.id, {
          blockId: item.item.block.id,
          page: item.item.block.page,
        });
      }
    },
    [book.id, saveProgress],
  );
  const restoreResize = useCallback(() => {
    if (pendingAnchor.current === null) return;
    pendingAnchor.current = null;
    setPinchReport(rows[anchor.current]?.block.id ?? "");
  }, [rows]);
  const reflowAt = useCallback(
    (index: number, typography: { fontSize?: number; quranSize?: number; quranFont?: number }) => {
      pendingAnchor.current = index;
      anchor.current = index;
      prependArmed.current = false;
      lastScroll.current = 0;
      setVisible(index);
      setWindow((w) => ({ start: index, generation: w.generation + 1 }));
      update(typography);
    },
    [update],
  );
  const changeSize = useCallback(
    (value: number) => {
      const next = Math.round(Math.max(14, Math.min(34, value)));
      if (next === currentSize.current) return;
      reflowAt(anchor.current, { fontSize: next });
    },
    [reflowAt],
  );
  const pinchBegin = useCallback(() => {
    activePinch.current = true;
    size.current = currentSize.current;
    finalSize.current = currentSize.current;
    pinchAnchor.current = anchor.current;
    setPinching(true);
  }, []);
  const pinchUpdate = useCallback((e: { scale: number }) => {
    finalSize.current = Math.round(
      Math.max(14, Math.min(34, size.current * e.scale)),
    );
    setPreviewScale(finalSize.current / size.current);
  }, []);
  const pinchEnd = useCallback(() => {
    if (!activePinch.current) return;
    activePinch.current = false;
    setPinching(false);
    setPreviewScale(1);
    if (finalSize.current !== currentSize.current) {
      reflowAt(pinchAnchor.current, { fontSize: finalSize.current });
    }
  }, [reflowAt]);
  useEffect(() => {
    if (!__DEV__ || params.dev !== "pinch") return;
    const timers = [23, 29, 18, 32, 23].map((value, i) =>
      setTimeout(
        () => {
          pinchBegin();
          pinchUpdate({ scale: value / currentSize.current });
          pinchEnd();
        },
        5000 + i * 5000,
      ),
    );
    return () => timers.forEach(clearTimeout);
  }, [params.dev, pinchBegin, pinchUpdate, pinchEnd]);
  // Gesture builder registers callbacks; it does not invoke them during render.
  /* eslint-disable react-hooks/refs -- Gesture builder only registers event callbacks. */
  const pinch = useMemo(
    () =>
      Gesture.Pinch()
        .runOnJS(true)
        .onStart(pinchBegin)
        .onUpdate(pinchUpdate)
        .onFinalize(pinchEnd),
    [pinchBegin, pinchUpdate, pinchEnd],
  );
  /* eslint-enable react-hooks/refs */
  const onSelect = useCallback(
    (blockId: string, start: number, end: number) => {
      touchKept.current = true;
      const text = blockText(rows.find((r) => r.block.id === blockId)!.block);
      setSelection({ blockId, ...wordBounds(text, start, end) });
      setColorMode(false);
    },
    [rows],
  );
  const onWord = useCallback((blockId: string, start: number, end: number) => {
    setSelection((s) => {
      if (s?.blockId === blockId && start < s.end && end > s.start) {
        touchKept.current = true;
        return s;
      }
      return undefined;
    });
  }, []);
  const onMove = useCallback(
    (edge: "start" | "end", start: number, end: number) => {
      touchKept.current = true;
      setSelection((s) => {
        if (!s) return s;
        const text = blockText(
          rows.find((r) => r.block.id === s.blockId)!.block,
        );
        const bounds = wordBounds(text, start, end);
        const nextStart =
          edge === "start" && bounds.start < s.end ? bounds.start : s.start;
        const nextEnd =
          edge === "end" && bounds.end > s.start ? bounds.end : s.end;
        return nextStart === s.start && nextEnd === s.end
          ? s
          : { ...s, start: nextStart, end: nextEnd };
      });
    },
    [rows],
  );
  const onDrag = useCallback((active: boolean) => {
    touchKept.current = true;
    setDragging(active);
  }, []);
  const selectedBlock = rows.find(
    (r) => r.block.id === selection?.blockId,
  )?.block;
  const selectedText =
    selectedBlock && selection
      ? blockText(selectedBlock).slice(selection.start, selection.end)
      : "";
  const existing = marks.find(
    (m) =>
      m.kind === "highlight" &&
      m.bookId === book.id &&
      m.blockId === selection?.blockId &&
      m.start < selection.end &&
      m.end > selection.start,
  );
  const save = useCallback(
    (
      kind: Mark["kind"],
      color = existing?.color ?? colors[0],
      bold = existing?.bold ?? false,
      italic = existing?.italic ?? false,
    ) => {
      if (!selection || !selectedBlock) return;
      putMark({
        id:
          kind === "highlight" && existing
            ? existing.id
            : `${Date.now()}-${Math.random()}`,
        kind,
        bookId: book.id,
        blockId: selection.blockId,
        start: selection.start,
        end: selection.end,
        color,
        bold,
        italic,
        text: selectedText,
        note: kind === "note" ? note : undefined,
        page: selectedBlock.page,
      });
      setNotice(es.saved);
      if (kind !== "highlight") {
        setSelection(undefined);
        setNoteOpen(false);
      }
    },
    [selection, selectedBlock, putMark, existing, book.id, selectedText, note],
  );
  const marksByBlock = useMemo(() => {
    const result: Record<string, Mark[]> = {};
    for (const m of marks)
      if (m.bookId === book.id) (result[m.blockId] ??= []).push(m);
    return result;
  }, [marks, book.id]);
  const font = settings.font
    ? "LibreBaskerville_400Regular"
    : "EBGaramond_400Regular";
  const typography = arabicTypography(settings);
  const arabicFont = arabicFontsLoaded ? typography.font : undefined;
  const arabicSize = yawshan ? typography.size : undefined;
  const current = rows[visible] ?? rows[0];
  // Stable list props: scrolling (footer page), pinch previews and the panels
  // re-render this screen, but visible blocks only re-render when their own
  // inputs change.
  const testMove = __DEV__ && params.dev === "handles";
  const extraData = useMemo(
    () => ({ selection, marks, settings }),
    [selection, marks, settings],
  );
  const contentContainerStyle = useMemo(
    () => ({ paddingHorizontal: 25, paddingBottom: viewportHeight }),
    [viewportHeight],
  );
  const listStyle = useMemo(
    () => ({ transform: [{ scale: previewScale }] }),
    [previewScale],
  );
  const renderItem = useCallback(
    ({ item }: { item: Row }) => (
      <BlockView
        row={item}
        bookId={book.id}
        fontSize={settings.fontSize}
        font={font}
        arabicFont={arabicFont}
        arabicSize={arabicSize}
        color={p.text}
        muted={p.muted}
        selection={selection?.blockId === item.block.id ? selection : undefined}
        marks={marksByBlock[item.block.id] ?? emptyMarks}
        onWord={onWord}
        onSelect={onSelect}
        onMove={onMove}
        onDrag={onDrag}
        testMove={testMove}
      />
    ),
    [
      book.id,
      settings.fontSize,
      font,
      arabicFont,
      arabicSize,
      p.text,
      p.muted,
      selection,
      marksByBlock,
      onWord,
      onSelect,
      onMove,
      onDrag,
      testMove,
    ],
  );
  const onJump = useCallback(
    (id: string) => {
      setSelection(undefined);
      scrollTo(rows.findIndex((r) => r.block.id === id));
    },
    [rows, scrollTo],
  );
  const closeToc = useCallback(() => setToc(false), []);
  return (
    <View style={{ flex: 1, backgroundColor: p.bg, paddingTop: insets.top }}>
      <View
        onTouchStart={() => setSelection(undefined)}
        style={{
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          paddingHorizontal: 18,
          paddingVertical: 10,
          backgroundColor: p.paper + "ED",
          borderBottomWidth: 1,
          borderColor: p.line,
        }}
      >
        <Pressable
          accessibilityLabel={es.back}
          onPress={() => router.replace("/")}
          style={{ padding: 10 }}
        >
          <Ionicons
            accessible={false}
            accessibilityElementsHidden
            importantForAccessibility="no-hide-descendants"
            name="chevron-back"
            size={24}
            color={p.text}
          />
        </Pressable>
        <Label
          numberOfLines={1}
          style={{ fontSize: 14, flex: 1, textAlign: "center", color: p.muted }}
        >
          {book.title}
        </Label>
        <Pressable
          accessibilityLabel={es.toc}
          onPress={() => setToc(true)}
          style={{ padding: 10 }}
        >
          <Ionicons
            accessible={false}
            accessibilityElementsHidden
            importantForAccessibility="no-hide-descendants"
            name="list-outline"
            size={24}
            color={p.text}
          />
        </Pressable>
      </View>
      <GestureDetector gesture={pinch}>
        <FlatList
          ref={list}
          key={window.generation}
          maintainVisibleContentPosition={{ minIndexForVisible: 0 }}
          onStartReached={prepend}
          onStartReachedThreshold={2}
          onScrollBeginDrag={() => {
            prependArmed.current = true;
          }}
          scrollEnabled={!pinching && !dragging}
          onContentSizeChange={() => {
            requestAnimationFrame(restoreResize);
          }}
          onTouchStart={() => {
            touchKept.current = false;
          }}
          onTouchEnd={() => {
            if (selection)
              requestAnimationFrame(() => {
                if (!touchKept.current) {
                  setSelection(undefined);
                  setColorMode(false);
                }
              });
          }}
          onScroll={(e) => {
            const y = e.nativeEvent.contentOffset.y;
            if (y < lastScroll.current && y < viewportHeight * 2) prepend();
            lastScroll.current = y;
          }}
          scrollEventThrottle={32}
          style={listStyle}
          data={windowRows}
          keyExtractor={keyOf}
          contentContainerStyle={contentContainerStyle}
          initialNumToRender={10}
          windowSize={7}
          onViewableItemsChanged={onViewable}
          viewabilityConfig={viewabilityConfig}
          extraData={extraData}
          renderItem={renderItem}
        />
      </GestureDetector>
      <View
        style={{
          borderTopWidth: 1,
          borderColor: p.line,
          paddingHorizontal: 17,
          paddingTop: 11,
          alignItems: "center",
          paddingBottom: Math.max(12, insets.bottom),
          flexDirection: "row",
          gap: 10,
          backgroundColor: p.paper + "ED",
        }}
      >
        <Label
          numberOfLines={1}
          style={{ fontSize: 14, color: p.muted, flex: 1 }}
        >
          {current?.section}
        </Label>
        <Label style={{ fontSize: 14, color: p.muted }}>
          {es.page} {current?.block.page}
        </Label>
        <Pressable
          onPress={() => {
            setSelection(undefined);
            setThemes(true);
          }}
          accessibilityLabel={yawshan ? es.quran.font : es.theme}
          accessibilityRole="button"
          style={{
            minWidth: 44,
            minHeight: 44,
            alignItems: "center",
            justifyContent: "center",
          }}
          onLongPress={() => changeSize(settings.fontSize + 1)}
        >
          <Label style={{ fontSize: 19, color: p.text }}>Aa</Label>
        </Pressable>
      </View>
      {selection && !noteOpen && (
        <View
          style={{
            position: "absolute",
            bottom: insets.bottom + 65,
            left: 12,
            right: 12,
            backgroundColor: "#303442",
            borderRadius: 22,
            padding: 14,
            shadowColor: "#000",
            shadowOpacity: 0.25,
            shadowRadius: 8,
            elevation: 8,
          }}
        >
          {colorMode ? (
            <>
              <View
                style={{
                  flexDirection: "row",
                  justifyContent: "space-around",
                  alignItems: "center",
                  marginBottom: 12,
                }}
              >
                {colors.map((c, i) => (
                  <Pressable
                    key={c}
                    accessibilityLabel={es.colors[i]}
                    onPress={() => save("highlight", c)}
                    style={{
                      width: 44,
                      height: 44,
                      borderRadius: 22,
                      backgroundColor: c,
                      borderWidth: existing?.color === c ? 3 : 0,
                      borderColor: "#fff",
                    }}
                  />
                ))}
              </View>
              <View
                style={{ flexDirection: "row", gap: 12, alignItems: "center" }}
              >
                <Pressable
                  accessibilityLabel={es.bold}
                  onPress={() => save("highlight", undefined, !existing?.bold)}
                  style={{
                    padding: 12,
                    minHeight: 44,
                    minWidth: 44,
                    backgroundColor: "#484D5D",
                    borderRadius: 6,
                  }}
                >
                  <Text style={{ color: "#fff", fontWeight: "bold" }}>B</Text>
                </Pressable>
                <Pressable
                  accessibilityLabel={es.italic}
                  onPress={() =>
                    save("highlight", undefined, undefined, !existing?.italic)
                  }
                  style={{
                    padding: 12,
                    minHeight: 44,
                    minWidth: 44,
                    backgroundColor: "#484D5D",
                    borderRadius: 6,
                  }}
                >
                  <Text style={{ color: "#fff", fontStyle: "italic" }}>I</Text>
                </Pressable>
                <Pressable
                  onPress={() => {
                    marks
                      .filter(
                        (m) =>
                          m.kind === "highlight" &&
                          m.bookId === book.id &&
                          m.blockId === selection.blockId &&
                          m.start < selection.end &&
                          m.end > selection.start,
                      )
                      .forEach((m) => deleteMark(m.id));
                    setSelection(undefined);
                  }}
                  style={{ padding: 12, minHeight: 44, marginLeft: "auto" }}
                >
                  <Text style={{ color: "#F2B1A7", fontSize: 12 }}>
                    {es.remove}
                  </Text>
                </Pressable>
              </View>
            </>
          ) : (
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                justifyContent: "space-between",
              }}
            >
              {[
                {
                  title: es.highlight,
                  icon: "ellipse",
                  action: () => setColorMode(true),
                },
                {
                  title: es.note,
                  icon: "create-outline",
                  action: () => {
                    setNote("");
                    setNoteOpen(true);
                  },
                },
                {
                  title: es.copy,
                  icon: "copy-outline",
                  action: () => {
                    void Clipboard.setStringAsync(selectedText);
                    setNotice(es.copied);
                    setSelection(undefined);
                  },
                },
                {
                  title: es.share,
                  icon: "share-outline",
                  action: () => void Share.share({ message: selectedText }),
                },
                {
                  title: es.bookmark,
                  icon: "bookmark-outline",
                  action: () => save("bookmark"),
                },
                {
                  title: es.all,
                  icon: "grid-outline",
                  action: () =>
                    selectedBlock &&
                    setSelection({
                      ...selection,
                      start: 0,
                      end: blockText(selectedBlock).length,
                    }),
                },
              ].map((a) => (
                <Pressable
                  key={a.title}
                  accessibilityLabel={a.title}
                  onPress={a.action}
                  style={{
                    minHeight: 44,
                    paddingVertical: 8,
                    alignItems: "center",
                    width: "33%",
                  }}
                >
                  <Ionicons
                    accessible={false}
                    accessibilityElementsHidden
                    importantForAccessibility="no-hide-descendants"
                    name={
                      a.icon as React.ComponentProps<typeof Ionicons>["name"]
                    }
                    size={23}
                    color={a.title === es.highlight ? "#F2D856" : "#fff"}
                    style={{ marginBottom: 6 }}
                  />
                  <Text
                    maxFontSizeMultiplier={2}
                    style={{ color: "#fff", fontSize: 13, textAlign: "center" }}
                  >
                    {a.title}
                  </Text>
                </Pressable>
              ))}
            </View>
          )}
          <Pressable
            onPress={() => setSelection(undefined)}
            accessibilityRole="button"
            style={{ alignSelf: "center", padding: 12, minHeight: 44 }}
          >
            <Text style={{ fontSize: 15, color: "#D5D8E0" }}>{es.close}</Text>
          </Pressable>
        </View>
      )}
      {__DEV__ && params.dev === "pinch" && (
        <Label
          style={{
            position: "absolute",
            bottom: 85,
            left: 20,
            fontSize: 11,
            color: p.accent,
          }}
        >
          Ancla: {pinchReport} · {settings.fontSize}px
        </Label>
      )}
      {notice && (
        <View
          style={{
            position: "absolute",
            bottom: 95,
            alignSelf: "center",
            backgroundColor: p.accent,
            padding: 12,
            borderRadius: 14,
          }}
        >
          <Label style={{ color: p.accentText, fontSize: 13 }}>{notice}</Label>
        </View>
      )}
      <ThemePicker
        visible={themes}
        onClose={() => setThemes(false)}
        typography={yawshan ? (
          <ArabicFontControls
            fontIndex={typography.fontIndex}
            size={typography.size}
            onFont={(quranFont) => reflowAt(anchor.current, { quranFont })}
            onSize={(quranSize) => reflowAt(anchor.current, { quranSize })}
          />
        ) : undefined}
      />
      <ContentsPanel
        visible={toc}
        onClose={closeToc}
        book={book}
        currentIndex={visible}
        page={current?.block.page ?? 1}
        devTab={params.dev === "index-marks" ? 1 : 0}
        onJump={onJump}
      />
      <Sheet
        title={es.note}
        visible={noteOpen}
        onClose={() => setNoteOpen(false)}
      >
        <Label
          style={{
            fontFamily: font,
            fontSize: 18,
            color: p.muted,
            marginBottom: 15,
          }}
        >
          {selectedText}
        </Label>
        <TextInput
          autoFocus
          multiline
          placeholder={es.notePlaceholder}
          placeholderTextColor={p.muted}
          value={note}
          onChangeText={setNote}
          style={{
            backgroundColor: p.bg,
            color: p.text,
            borderRadius: 12,
            padding: 16,
            minHeight: 120,
            fontSize: 17,
            marginBottom: 15,
          }}
        />
        <Button title={es.save} onPress={() => save("note")} />
      </Sheet>
    </View>
  );
}

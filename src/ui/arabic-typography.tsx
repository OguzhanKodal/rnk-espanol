import Ionicons from "@expo/vector-icons/Ionicons";
import { Pressable, Text, View } from "react-native";
import { useFonts } from "expo-font";
import { AmiriQuran_400Regular } from "@expo-google-fonts/amiri-quran/400Regular";
import { ScheherazadeNew_400Regular } from "@expo-google-fonts/scheherazade-new/400Regular";
import { NotoNaskhArabic_400Regular } from "@expo-google-fonts/noto-naskh-arabic/400Regular";
import { es } from "../i18n/es";
import { Label } from "./common";
import { usePalette } from "./store";

// Open (SIL OFL) naskh faces that cover every character of the Tanzil text.
const QURAN_FONTS = [
  "AmiriQuran_400Regular",
  "ScheherazadeNew_400Regular",
  "NotoNaskhArabic_400Regular",
] as const;
const BISMILLAH_SAMPLE = "بِسْمِ ٱللَّهِ ٱلرَّحْمَـٰنِ ٱلرَّحِيمِ";
const MIN_SIZE = 18,
  MAX_SIZE = 46,
  DEFAULT_SIZE = 27;
export const clampSize = (n: number) =>
  Math.round(Math.max(MIN_SIZE, Math.min(MAX_SIZE, n)));
// Tanzil writes pause marks as separate tokens (" ۖ "). A no-break space keeps
// each mark on its word's line; attaching it instead makes Scheherazade draw
// "رَيْبَۛ" like "ث". Display only: the data stays verbatim.
export const keepMarks = (t: string) => t.replace(/ ([\u06D6-\u06DC])/g, "\u00A0$1");
// Ottoman-typed editions write the long (vertical) kasra as U+06EA, which naskh
// faces draw as a diamond. Show it as U+0656 like the Risale-i Nur corpus
// ("رَحٖيمُ"). One code unit for one, so selection offsets stay valid.
export const showArabic = (t: string) => t.replace(/\u06EA/g, "\u0656");

const faces = {
  AmiriQuran_400Regular,
  ScheherazadeNew_400Regular,
  NotoNaskhArabic_400Regular,
};

export function useArabicFonts() {
  return useFonts(faces);
}

export function arabicTypography(settings: { quranFont?: number; quranSize?: number }) {
  const fontIndex = Math.max(
    0, Math.min(QURAN_FONTS.length - 1, settings.quranFont ?? 0),
  );
  return {
    fontIndex,
    font: QURAN_FONTS[fontIndex],
    size: clampSize(settings.quranSize ?? DEFAULT_SIZE),
  };
}

export function ArabicFontControls({
  fontIndex,
  size,
  onFont,
  onSize,
}: {
  fontIndex: number;
  size: number;
  onFont: (index: number) => void;
  onSize: (size: number) => void;
}) {
  const p = usePalette();
  return (
    <View style={{ gap: 10 }}>
      <Label style={{ fontSize: 15, fontWeight: "600", color: p.muted }}>
        {es.quran.font}
      </Label>
      {QURAN_FONTS.map((family, i) => {
        const selected = i === fontIndex;
        return (
          <Pressable
            key={family}
            accessibilityRole="radio"
            accessibilityState={{ checked: selected }}
            accessibilityLabel={es.quran.fonts[i].name}
            onPress={() => onFont(i)}
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 12,
              paddingHorizontal: 14,
              paddingVertical: 8,
              borderRadius: 14,
              borderWidth: selected ? 2 : 1,
              borderColor: selected ? p.accent : p.line,
              backgroundColor: p.bg,
            }}
          >
            <View style={{ flex: 1 }}>
              <Label style={{ fontSize: 16, fontWeight: "600" }}>
                {es.quran.fonts[i].name}
              </Label>
              <Label style={{ fontSize: 13, color: p.muted }}>
                {es.quran.fonts[i].note}
              </Label>
            </View>
            <Text
              style={{
                fontFamily: family,
                fontSize: 22,
                lineHeight: 46,
                color: p.text,
                writingDirection: "rtl",
              }}
            >
              {BISMILLAH_SAMPLE}
            </Text>
          </Pressable>
        );
      })}
      <View
        style={{
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          marginTop: 6,
        }}
      >
        <Label style={{ fontSize: 15, fontWeight: "600", color: p.muted }}>
          {`${es.quran.size} · ${size}`}
        </Label>
        <View style={{ flexDirection: "row", gap: 10 }}>
          {(
            [
              [-2, es.quran.smaller, "remove"],
              [2, es.quran.larger, "add"],
            ] as const
          ).map(([step, label, icon]) => (
            <Pressable
              key={icon}
              accessibilityRole="button"
              accessibilityLabel={label}
              disabled={clampSize(size + step) === size}
              onPress={() => onSize(clampSize(size + step))}
              style={({ pressed }) => ({
                width: 48,
                height: 44,
                borderRadius: 12,
                alignItems: "center",
                justifyContent: "center",
                backgroundColor: pressed ? p.line : p.bg,
                borderWidth: 1,
                borderColor: p.line,
                opacity: clampSize(size + step) === size ? 0.4 : 1,
              })}
            >
              <Ionicons name={icon} size={22} color={p.text} />
            </Pressable>
          ))}
        </View>
      </View>
    </View>
  );
}

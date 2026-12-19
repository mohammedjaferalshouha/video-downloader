// content.js - Browser Media Extractor (مع إرسال التحليل إلى background.js)

// يمكن فتح الإضافة أكثر من مرة في الصفحة نفسها. يمنع هذا الحارس إعادة حقن
// الملف وتعريف الثوابت أو مستمعات الرسائل مرة أخرى.
if (!globalThis.__browserMediaExtractorContentLoaded) {
globalThis.__browserMediaExtractorContentLoaded = true;

// Bridge passive MAIN-world manifest observations (Master Playlist / resolution / HLS subtitles / variants / audio) to background.js
window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data || event.data.__bmeManifestMeta !== true) return;
    try {
        chrome.runtime.sendMessage({
            action: 'manifestObserved',
            url: event.data.url,
            isMaster: Boolean(event.data.isMaster),
            type: event.data.type,
            quality: event.data.quality || '',
            contentType: event.data.contentType || '',
            referer: window.location.href,
            subtitles: Array.isArray(event.data.subtitles) ? event.data.subtitles : [],
            variants: Array.isArray(event.data.variants) ? event.data.variants : [],
            audioTracks: Array.isArray(event.data.audioTracks) ? event.data.audioTracks : []
        }, () => { void chrome.runtime.lastError; });
    } catch {}
});
try { window.postMessage({ __bmeManifestReplay: true }, '*'); } catch {}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (
        request
        && typeof request === 'object'
        && !Array.isArray(request)
        && request.action === 'extractMedia'
        && sender
        && sender.id === chrome.runtime.id
    ) {
        (async () => {
            const links = await extractMediaLinks();
            sendResponse(links);
        })();
        return true;
    }
});

// ===== دالة تنظيف وتصفية روابط MP4 =====
function cleanAndFilterMP4Url(url) {
    const cleanedUrl = url.replace(/&amp;/g, '&');
    const forbiddenPatterns = ['&amp;', '<div', '</div>', '<span', '</span>'];
    for (const pattern of forbiddenPatterns) {
        if (cleanedUrl.includes(pattern)) {
            return null;
        }
    }
    return cleanedUrl;
}

// ===== دوال اكتشاف لغة الترجمات =====
const SUBTITLE_LANGUAGE_MAP = {
  ar: 'Arabic',
  en: 'English',
  ko: 'Korean',
  fr: 'French',
  es: 'Spanish',
  de: 'German',
  it: 'Italian',
  ru: 'Russian',
  tr: 'Turkish',
  ja: 'Japanese',
  zh: 'Chinese',
  pt: 'Portuguese',
  hi: 'Hindi',
  nl: 'Dutch',
  pl: 'Polish',
  sv: 'Swedish',
  no: 'Norwegian',
  da: 'Danish',
  fi: 'Finnish',
  el: 'Greek',
  he: 'Hebrew',
  th: 'Thai',
  vi: 'Vietnamese',
  id: 'Indonesian',
  ms: 'Malay',
  ro: 'Romanian',
  hu: 'Hungarian',
  cs: 'Czech',
  sk: 'Slovak',
  bg: 'Bulgarian',
  uk: 'Ukrainian',
  sr: 'Serbian',
  hr: 'Croatian',
  sl: 'Slovenian',
  et: 'Estonian',
  lv: 'Latvian',
  lt: 'Lithuanian',
  fa: 'Persian',
  ur: 'Urdu',
  fil: 'Filipino',
  tl: 'Filipino',
  km: 'Khmer'
};

const LANGUAGE_ALIASES = {
  'arabic': 'ar',
  'english': 'en',
  'korean': 'ko',
  'french': 'fr',
  'spanish': 'es',
  'german': 'de',
  'italian': 'it',
  'russian': 'ru',
  'turkish': 'tr',
  'japanese': 'ja',
  'chinese': 'zh',
  'portuguese': 'pt',
  'hindi': 'hi',
  'dutch': 'nl',
  'polish': 'pl',
  'swedish': 'sv',
  'norwegian': 'no',
  'danish': 'da',
  'finnish': 'fi',
  'greek': 'el',
  'hebrew': 'he',
  'thai': 'th',
  'vietnamese': 'vi',
  'indonesian': 'id',
  'malay': 'ms',
  'romanian': 'ro',
  'hungarian': 'hu',
  'czech': 'cs',
  'slovak': 'sk',
  'bulgarian': 'bg',
  'ukrainian': 'uk',
  'serbian': 'sr',
  'croatian': 'hr',
  'slovenian': 'sl',
  'estonian': 'et',
  'latvian': 'lv',
  'lithuanian': 'lt',
  'persian': 'fa',
  'farsi': 'fa',
  'urdu': 'ur',
  'filipino': 'fil',
  'tagalog': 'fil',
  'khmer': 'km',
  'ara': 'ar',
  'eng': 'en',
  'kor': 'ko',
  'fre': 'fr',
  'fra': 'fr',
  'spa': 'es',
  'ger': 'de',
  'deu': 'de',
  'ita': 'it',
  'rus': 'ru',
  'tur': 'tr',
  'jap': 'ja',
  'jpn': 'ja',
  'chi': 'zh',
  'zho': 'zh',
  'por': 'pt',
  'hin': 'hi',
  'dut': 'nl',
  'nld': 'nl',
  'pol': 'pl',
  'swe': 'sv',
  'nor': 'no',
  'dan': 'da',
  'fin': 'fi',
  'gre': 'el',
  'ell': 'el',
  'heb': 'he',
  'tha': 'th',
  'vie': 'vi',
  'ind': 'id',
  'may': 'ms',
  'msa': 'ms',
  'rum': 'ro',
  'ron': 'ro',
  'hun': 'hu',
  'cze': 'cs',
  'ces': 'cs',
  'slo': 'sk',
  'slk': 'sk',
  'bul': 'bg',
  'ukr': 'uk',
  'srp': 'sr',
  'cro': 'hr',
  'slv': 'sl',
  'est': 'et',
  'lav': 'lv',
  'lit': 'lt',
  'per': 'fa',
  'fas': 'fa',
  'urd': 'ur'
};

const internalProbedSubtitleUrls = new Set();
const subtitleTextCache = new Map();
const subtitleNormalizedCache = new Map();
const failedSubtitleFetchUrls = new Set();
let lastKnownSubtitlesList = [];
let currentDetectedActiveSubtitleUrl = '';
let activeCueResolvePromise = null;

function normalizeSubtitleUrlForComparison(rawUrl) {
    if (!rawUrl) return '';
    try {
        const parsed = new URL(String(rawUrl).trim(), window.location.href);
        parsed.hash = '';
        return parsed.href;
    } catch {
        return String(rawUrl).split('#')[0].trim();
    }
}

function cacheSubtitleText(url, text) {
    if (!url || !text || typeof text !== 'string') return;
    subtitleTextCache.set(url, text);
    subtitleNormalizedCache.delete(url);
    const normalized = normalizeSubtitleUrlForComparison(url);
    if (normalized) {
        subtitleTextCache.set(normalized, text);
        subtitleNormalizedCache.delete(normalized);
    }
}

function getCachedSubtitleText(url) {
    if (!url) return '';
    if (subtitleTextCache.has(url)) return subtitleTextCache.get(url) || '';
    const normalized = normalizeSubtitleUrlForComparison(url);
    return (normalized && subtitleTextCache.get(normalized)) || '';
}

function setKnownSubtitlesList(list) {
    if (!Array.isArray(list) || list.length === 0) return;
    const seen = new Set();
    const merged = [];
    for (const item of list) {
        const rawUrl = (item && typeof item === 'object') ? item.url : item;
        if (!rawUrl || isThumbnailSubtitleUrl(rawUrl)) continue;
        const key = normalizeSubtitleUrlForComparison(rawUrl) || rawUrl;
        if (seen.has(key)) continue;
        seen.add(key);
        merged.push(typeof item === 'object' ? { url: rawUrl, type: item.type || item.language || '', language: item.language || item.type || '' } : { url: rawUrl, type: '', language: '' });
    }
    if (merged.length > 0) {
        lastKnownSubtitlesList = merged;
    }
}

function markInternalProbedSubtitleUrl(url) {
    if (!url) return Promise.resolve();
    internalProbedSubtitleUrls.add(url);
    const normalized = normalizeSubtitleUrlForComparison(url);
    if (normalized) internalProbedSubtitleUrls.add(normalized);
    return new Promise((resolve) => {
        try {
            if (/^https?:/i.test(normalized || url)) {
                chrome.runtime.sendMessage(
                    { action: 'markInternalSubtitleProbe', url: normalized || url },
                    () => { void chrome.runtime.lastError; resolve(); }
                );
                setTimeout(resolve, 150);
                return;
            }
        } catch {}
        resolve();
    });
}

function isInternalProbedSubtitleUrl(url) {
    if (!url) return false;
    if (internalProbedSubtitleUrls.has(url)) return true;
    const normalized = normalizeSubtitleUrlForComparison(url);
    return Boolean(normalized && internalProbedSubtitleUrls.has(normalized));
}

function setCurrentActiveSubtitleUrl(url) {
    if (!url || isThumbnailSubtitleUrl(url)) return;
    let normalizedUrl = url;
    try {
        normalizedUrl = new URL(url, window.location.href).href;
    } catch {}
    const changed = !isSameSubtitleUrl(currentDetectedActiveSubtitleUrl, normalizedUrl);
    currentDetectedActiveSubtitleUrl = normalizedUrl;
    globalThis.bmeActiveSubtitleUrl = normalizedUrl;
    try {
        if (/^(?:https?:|blob:https?:)/i.test(normalizedUrl)) {
            chrome.runtime.sendMessage(
                { action: 'setActiveSubtitle', url: normalizedUrl },
                () => { void chrome.runtime.lastError; }
            );
        }
    } catch {}
    if (changed) {
        try {
            window.dispatchEvent(new CustomEvent('bme-active-subtitle-changed', { detail: { url: normalizedUrl } }));
        } catch {}
    }
}

function isSameSubtitleUrl(urlA, urlB) {
    if (!urlA || !urlB) return false;
    if (urlA === urlB) return true;
    const normA = normalizeSubtitleUrlForComparison(urlA);
    const normB = normalizeSubtitleUrlForComparison(urlB);
    if (normA && normB && normA === normB) return true;
    try {
        const parsedA = new URL(normA);
        const parsedB = new URL(normB);
        if (
            parsedA.pathname === parsedB.pathname &&
            parsedA.search === parsedB.search &&
            parsedA.pathname.length > 1
        ) {
            return true;
        }
    } catch {}
    return false;
}

function isThumbnailSubtitleUrl(url) {
    if (!url) return false;
    const lower = String(url).toLowerCase();
    if (/[?&]vtt=vtt\.vtt(?:[&#]|$)/i.test(lower)) return true;
    if (/\.(?:jpg|jpeg|png|webp|mp4)\?vtt=/i.test(lower)) return true;
    if (/\/(?:thumb(?:nail)?s?_?vtt|sprites?_?vtt|storyboard_?vtt)(?:\/|[?#]|$)/i.test(lower)) return true;
    if (/\/(?:episode[-_])?seek[-_]?previews?(?:\/|[?#]|$)/i.test(lower)) return true;
    if (/(?:[\/_.-]|^)(?:thumb(?:nail)?s?|sprites?|storyboard|preview|seek|timeline|scrub|blurhash)(?:[\/_.-]|\b)[^?#]*\.vtt(?:[?#]|$)/i.test(lower)) {
        return true;
    }
    return false;
}

function tryDecodeBase64SubtitleStem(filename) {
    if (!filename) return '';
    let decodedName = filename;
    try { decodedName = decodeURIComponent(filename); } catch {}
    const stem = decodedName.replace(/\.(?:srt|vtt|webvtt|ass|ssa|sub|ttml|dfxp|smi|lrc|txt)(?:\.(?:png|jpg|jpeg|webp))?$/i, '');
    if (!/^[A-Za-z0-9+/]{8,}={0,2}$/.test(stem) || stem.length % 4 !== 0) return '';
    try {
        const raw = atob(stem);
        if (/^[\x20-\x7E]+$/.test(raw)) {
            return raw;
        }
    } catch {}
    return '';
}

function isSpriteVttContent(content) {
    if (!content || typeof content !== 'string') return false;
    const sample = content.slice(0, 4000);
    return /\.(?:jpg|jpeg|png|webp)(?:#xywh=\d+,\d+,\d+,\d+|\?[^\s]*#xywh=)/i.test(sample);
}

async function fetchSubtitleContent(url) {
    if (url) await markInternalProbedSubtitleUrl(url);
    try {
        const response = await fetch(url, { signal: AbortSignal.timeout(5000) });
        if (!response.ok) return null;
        const text = await response.text();
        if (text && url) {
            cacheSubtitleText(url, text);
        }
        return text;
    } catch (e) {
        console.warn('Failed to fetch subtitle:', url, e);
        return null;
    }
}

function detectLanguageFromText(rawContent) {
    if (!rawContent) return 'Unknown Language';
    const rawStr = String(rawContent);
    const headerSlice = rawStr.slice(0, 800);
    const vttHeaderLang = headerSlice.match(/^\s*(?:Language|Lang)\s*:\s*([a-z]{2,3})(?:[-_][a-z0-9]+)?\s*$/im);
    const xmlHeaderLang = headerSlice.match(/\b(?:xml:)?lang\s*=\s*["']([a-z]{2,3})(?:[-_][a-z0-9]+)?["']/i);
    const explicitHeaderCode = (vttHeaderLang?.[1] || xmlHeaderLang?.[1] || '').toLowerCase();
    if (explicitHeaderCode) {
        const mappedCode = LANGUAGE_ALIASES[explicitHeaderCode] || explicitHeaderCode;
        if (SUBTITLE_LANGUAGE_MAP[mappedCode]) return SUBTITLE_LANGUAGE_MAP[mappedCode];
    }

    const text = rawStr
        .replace(/[\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]/g, ' ')
        .replace(/\{[^}]*\}/g, ' ')
        .replace(/<[^>]+>/g, ' ')
        .replace(/^\s*WEBVTT.*$/gim, ' ')
        .replace(/^\s*\d+\s*$/gm, ' ')
        .replace(/^\s*\d{1,2}:\d{2}(?::\d{2})?[\s,.-]+-->.*$/gm, ' ')
        .slice(0, 24000);

    const countMatches = (re) => (text.match(re) || []).length;

    // 1. Arabic / Persian / Urdu script family (scored by character + distinct vocabulary frequency)
    const arabicScriptCount = countMatches(/[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/g);
    if (arabicScriptCount >= 8) {
        const urduChars = countMatches(/[\u0679\u0688\u0691\u06BA\u06D2\u06BE]/g);
        const urduWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:ہے|ہیں|اور|میں|کی|کو|سے|آپ|یہ|تھا|تھی|تھے|نہیں|کیا|رہا|رہی|رہے|سکتا|سکتی|لیے|اپنے|اپنی|مجھے|تمہیں|ہمیں|کیوں|کہاں|کچھ)(?=$|[^\u0600-\u06FF])/g);
        const persianUniqueChars = countMatches(/[\u067E\u0686\u0698\u06AF]/g);
        const persianKafYeh = countMatches(/[\u06A9\u06CC]/g);
        const persianWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:این|است|نیست|شما|برای|چطور|خیلی|دارد|دارم|داری|دارند|شود|بشود|میشود|می‌شود|همین|آنها|وقتی|چرا|کجا|چیز|چیزی|کسی|هیچ|شاید|باید|میکنم|می‌کنم|میکند|می‌کند|امروز|دیروز|فردا|خودم|خودت|خودش)(?=$|[^\u0600-\u06FF])/g);
        const arabicSpecificChars = countMatches(/[\u0629\u0649\u0643\u064A\u0623\u0625\u0624\u0626]/g);
        const arabicAlPrefix = countMatches(/(?:^|[^\u0600-\u06FF])(?:و|ف|ب|ك|ل|لل)?ال[\u0621-\u064A]{2,}/g);
        const arabicWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:في|من|على|إلى|الى|هذا|هذه|ذلك|تلك|الذي|التي|الذين|كان|كانت|يكون|ليس|ليست|لا|لم|لن|هل|ماذا|لماذا|كيف|أين|اين|متى|نحن|أنت|انت|أنتم|أنا|انا|هو|هي|هم|مع|عن|عند|قبل|بعد|حتى|لكن|لأن|أو|او|ثم|قد|لقد|سوف|يا|كل|بعض|غير|فقط|الآن|الان|هنا|هناك|جدا|جداً|أيضا|أيضاً)(?=$|[^\u0600-\u06FF])/g);

        const urduScore = (urduChars * 5) + (urduWords * 6);
        const persianScore = (persianUniqueChars * 5) + (persianKafYeh * 2) + (persianWords * 6);
        const arabicScore = (arabicSpecificChars * 2) + (arabicAlPrefix * 3) + (arabicWords * 5);

        if (urduScore > arabicScore && urduScore > persianScore && (urduChars >= 2 || urduWords >= 2)) {
            return 'Urdu';
        }
        if (persianScore > arabicScore && persianScore >= urduScore && (persianUniqueChars >= 2 || persianWords >= 2 || persianKafYeh >= 5)) {
            return 'Persian';
        }
        return 'Arabic';
    }

    // 2. Cyrillic script family (Russian vs Ukrainian vs Serbian vs Bulgarian)
    const cyrillicCount = countMatches(/[\u0400-\u04FF]/g);
    if (cyrillicCount >= 8) {
        const ukScore = (countMatches(/[іїєґІЇЄҐ]/g) * 5) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:що|це|він|вона|вони|але|або|як|для|від|так|немає|бути|мене|тобі|його|її|коли|тут|дуже|тільки|вже|ще)(?=$|[^\u0400-\u04FF])/gi) * 6);
        const srScore = (countMatches(/[ђјљњћџЂЈЉЊЋЏ]/g) * 6) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:шта|ово|али|како|није|сам|смо|сте|ће|бих|који|која|овде|сада|већ|још|само|све|ништа)(?=$|[^\u0400-\u04FF])/gi) * 6);
        const bgScore = countMatches(/(?:^|[^\u0400-\u04FF])(?:какво|това|защо|когато|къде|съм|сме|сте|ще|няма|само|още|всичко|нищо|които|която|който|защото|много|тук|сега|вече)(?=$|[^\u0400-\u04FF])/gi) * 6;
        const ruScore = (countMatches(/[ыэёЫЭЁ]/g) * 3) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:что|это|как|для|его|она|они|мы|вы|ты|нет|быть|меня|тебя|очень|только|уже|еще|ещё|здесь|сейчас|когда|где|почему|все|всё|ничего|если|или)(?=$|[^\u0400-\u04FF])/gi) * 5);
        const bestCyrillic = [
            ['Ukrainian', ukScore],
            ['Serbian', srScore],
            ['Bulgarian', bgScore],
            ['Russian', ruScore],
        ].sort((a, b) => b[1] - a[1])[0];
        return bestCyrillic[1] > 0 ? bestCyrillic[0] : 'Russian';
    }

    // 3. Distinct Non-Latin Scripts
    if (countMatches(/[\u0590-\u05FF]/g) >= 5) return 'Hebrew';
    if (countMatches(/[\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]/g) >= 5) return 'Korean';
    if (countMatches(/[\u3040-\u309F\u30A0-\u30FF]/g) >= 3) return 'Japanese';
    if (countMatches(/[\u4E00-\u9FFF]/g) >= 5) return 'Chinese';
    if (countMatches(/[\u0370-\u03FF]/g) >= 5) return 'Greek';
    if (countMatches(/[\u0E00-\u0E7F]/g) >= 5) return 'Thai';
    if (countMatches(/[\u0900-\u097F]/g) >= 5) return 'Hindi';
    if (countMatches(/[\u1780-\u17FF]/g) >= 5) return 'Khmer';

    // 4. Latin script languages (scored by stopwords + distinctive diacritics)
    const latinProfiles = [
        ['English', /\b(the|and|that|this|with|from|have|you|for|not|are|was|were|what|when|where|your|they|will|would|could|should|about|there)\b/gi, null],
        ['Spanish', /\b(el|la|los|las|que|una|uno|para|con|por|est[aá]|est[aá]n|estoy|como|c[oó]mo|pero|m[aá]s|esto|eso|todo|nada|muy|bien|aqu[ií]|ahora|cuando|donde|porque|tiene|tengo|vamos)\b/gi, /[ñÑ¡¿]/g],
        ['French', /\b(le|la|les|des|une|que|qui|pour|avec|pas|est|dans|sur|plus|mais|nous|vous|ils|elle|sont|tout|bien|fait|[eê]tre|avoir|cette|m[eê]me|aussi|alors|encore|jamais|rien|tr[eè]s)\b/gi, /[œæŒÆ]/g],
        ['German', /\b(der|die|das|und|nicht|mit|ist|ich|ein|eine|einen|einem|f[uü]r|auf|wir|sie|was|wie|aber|oder|wenn|noch|nur|schon|mehr|haben|hat|sind|war|wird|kann|muss|hier|jetzt|immer|alles|nichts)\b/gi, /[ßäöüÄÖÜ]/g],
        ['Italian', /\b(il|lo|gli|che|non|con|per|una|uno|sono|sei|siamo|come|del|della|dei|degli|nel|nella|questo|questa|quello|quella|tutto|tutti|molto|bene|pi[uù]|anche|ancora|solo|quando|dove|perch[eé]|cosa|fatto|essere)\b/gi, null],
        ['Portuguese', /\b(que|n[aã]o|com|para|uma|est[aá]|est[aã]o|estou|como|dos|das|nos|nas|pelo|pela|isso|isto|aquilo|tudo|nada|muito|bem|mais|mas|voc[eê]|voc[eê]s|eles|elas|n[oó]s|meu|minha|seu|sua|tem|tenho|fazer|quando|onde|porque|ent[aã]o|agora|aqui|tamb[eé]m)\b/gi, /[ãõÃÕ]/g],
        ['Turkish', /\b(bir|ve|bu|ben|sen|biz|siz|onlar|i[cç]in|[cç]ok|mi|mı|mu|mü|değil|ile|olarak|ama|daha|kadar|gibi|var|yok|nasıl|neden|zaman|şimdi|burada|hi[cç]|şey|bunu|bana|sana|evet|hayır)\b/gi, /[ğşıĞŞİ]/g],
        ['Dutch', /\b(de|het|een|van|en|in|is|dat|op|te|voor|met|zijn|niet|aan|ook|als|maar|om|dan|of|wat|bij|nog|wel|geen|kan|naar|hem|haar|hun|wij|jij|jullie|deze|dit|heb|heeft|hebben|worden)\b/gi, null],
        ['Polish', /\b(nie|to|się|na|co|że|jak|ale|za|od|po|jest|są|był|była|będzie|mnie|ciebie|jego|jej|nas|was|tylko|już|jeszcze|bardzo|tutaj|teraz|kiedy|gdzie|dlaczego|wszystko|nic|mam|masz|może)\b/gi, /[ąćęłńśźżĄĆĘŁŃŚŹŻ]/g],
        ['Swedish', /\b(och|att|det|som|en|på|är|för|med|till|den|har|de|inte|om|ett|han|hon|men|var|jag|du|vi|ni|vad|hur|när|här|där|nu|bara|också|mycket|från|kan|ska|vill|måste|något|inget)\b/gi, /[åäöÅÄÖ]/g],
        ['Norwegian', /\b(og|det|som|til|på|for|med|har|den|ikke|om|ett|han|hun|men|var|jeg|du|vi|dere|hva|hvordan|når|hvor|her|der|nå|bare|også|mye|fra|kan|skal|vil|må|noe|ingenting|eller|dette)\b/gi, /[æøåÆØÅ]/g],
        ['Danish', /\b(og|det|som|til|på|for|med|har|den|ikke|om|han|hun|men|var|jeg|du|vi|hvad|hvordan|hvornår|hvor|her|der|nu|bare|også|meget|fra|kan|skal|vil|må|noget|intet|eller|dette|bliver|være)\b/gi, /[æøåÆØÅ]/g],
        ['Finnish', /\b(ja|on|ei|että|se|hän|mutta|kun|kuin|mitä|mikä|vain|nyt|tämä|tuo|minä|sinä|me|he|ovat|oli|ole|voi|pitää|kanssa|täällä|siellä|koska|jos|kuinka|miksi|kaikki|mitään|vielä|myös)\b/gi, null],
        ['Indonesian', /\b(yang|dan|di|ini|itu|untuk|dengan|tidak|bisa|ada|dari|dalam|akan|pada|juga|saya|aku|kamu|dia|mereka|kita|kami|apa|siapa|kapan|bagaimana|karena|tapi|sudah|belum|hanya|harus)\b/gi, null],
        ['Malay', /\b(yang|dan|di|ini|itu|untuk|dengan|tidak|boleh|ada|dari|daripada|dalam|akan|pada|juga|saya|awak|engkau|dia|mereka|kita|kami|apa|siapa|bila|bagaimana|kerana|tetapi|sudah|belum|hanya|tiada|kenapa)\b/gi, null],
        ['Vietnamese', /\b(và|của|là|có|trong|được|cho|không|người|với|một|những|này|đó|đã|sẽ|đang|tôi|bạn|anh|em|chúng|họ|gì|sao|khi|nào|đây|rất|như|nhưng|vì|nếu|phải|cũng|chỉ)\b/gi, /[ăâđêôơưĂÂĐÊÔƠƯ]/g],
        ['Romanian', /\b(și|în|de|la|cu|pe|pentru|nu|este|sunt|era|fost|că|ce|cum|când|unde|care|un|din|mai|dar|sau|dacă|eu|tu|el|ea|noi|voi|ei|acum|aici|tot|nimic|foarte|doar)\b/gi, /[ăâîșțĂÂÎȘȚşţ]/g],
        ['Hungarian', /\b(és|az|nem|hogy|egy|van|volt|lesz|mit|ki|mi|ez|de|vagy|ha|mert|én|te|még|már|csak|itt|ott|most|minden|semmi|nagyon|kell|tud|mikor|hol)\b/gi, /[őűŐŰ]/g],
        ['Czech', /\b(se|na|to|že|je|jsou|byl|byla|bude|do|pro|jak|co|kdo|kdy|kde|proč|ale|nebo|když|už|ještě|jen|tady|teď|všechno|nic|mám|máš|může|musí|jsme|jste|velmi)\b/gi, /[ěščřžůďťňĚŠČŘŽŮĎŤŇ]/g],
        ['Slovak', /\b(sa|na|to|že|je|sú|bol|bola|bude|do|pre|ako|čo|kto|kedy|kde|prečo|ale|alebo|keď|už|ešte|len|tu|teraz|všetko|nič|mám|máš|môže|musí|sme|ste|veľmi)\b/gi, /[ľščťžäňôŕĽŠČŤŽÄŇÔŔ]/g],
        ['Croatian', /\b(je|se|na|da|su|za|sa|od|do|što|tko|kako|kada|gdje|zašto|ali|ili|ako|nije|sam|si|smo|ste|ću|će|bio|bila|ovo|to|sve|ništa|samo|još|već|ovdje|sada)\b/gi, null],
        ['Slovenian', /\b(in|je|se|na|da|so|za|od|do|kaj|kdo|kako|kdaj|kje|zakaj|ampak|ali|če|ni|sem|si|smo|ste|bom|bo|bil|bila|to|vse|nič|samo|še|že|tukaj|zdaj|zelo)\b/gi, null],
        ['Filipino', /\b(ang|ng|mga|sa|na|at|ay|ko|mo|niya|namin|natin|nila|kayo|sila|ako|ikaw|siya|ito|iyan|iyon|hindi|wala|may|para|kung|bakit|saan|kailan|paano|lang|din|rin)\b/gi, null],
    ];

    let bestLang = 'Unknown Language';
    let bestScore = 0;
    for (const [lang, wordRe, charRe] of latinProfiles) {
        const wordHits = countMatches(wordRe);
        const charHits = charRe ? countMatches(charRe) : 0;
        const score = (wordHits * 3) + (charHits * 2);
        if (score > bestScore && wordHits >= 2) {
            bestScore = score;
            bestLang = lang;
        }
    }
    return bestScore >= 6 ? bestLang : 'Unknown Language';
}

function matchSubtitleLabelToLangCode(label) {
    if (!label) return null;
    const lowerLabel = String(label).toLowerCase().trim();
    if (!lowerLabel) return null;
    // 1. Exact or word-boundary match on full language names & aliases first (longest first)
    const aliasEntries = Object.entries(LANGUAGE_ALIASES).sort((a, b) => b[0].length - a[0].length);
    for (const [alias, code] of aliasEntries) {
        const escaped = alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        if (new RegExp(`(?:^|[^a-z0-9])${escaped}(?:$|[^a-z0-9])`, 'i').test(lowerLabel)) {
            return code;
        }
    }
    for (const [code, name] of Object.entries(SUBTITLE_LANGUAGE_MAP)) {
        const escapedName = name.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        if (new RegExp(`(?:^|[^a-z0-9])${escapedName}(?:$|[^a-z0-9])`, 'i').test(lowerLabel)) {
            return code;
        }
    }
    // 2. Strict word-boundary match on short ISO language codes
    for (const code of Object.keys(SUBTITLE_LANGUAGE_MAP)) {
        const escapedCode = code.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        if (new RegExp(`(?:^|[^a-z0-9])${escapedCode}(?:$|[^a-z0-9])`, 'i').test(lowerLabel)) {
            return code;
        }
    }
    return null;
}

function detectSubtitleLanguage(url, element = null, content = null) {
    let langCode = null;
    let detectedName = null;

    // 1. من العنصر (srclang أو label)
    if (element) {
        const srclang = element.srclang || (element.getAttribute && element.getAttribute('srclang'));
        if (srclang) {
            const cleanSrcLang = srclang.toLowerCase().trim().split(/[-_]/)[0];
            if (cleanSrcLang in SUBTITLE_LANGUAGE_MAP) {
                langCode = cleanSrcLang;
            } else if (cleanSrcLang in LANGUAGE_ALIASES) {
                langCode = LANGUAGE_ALIASES[cleanSrcLang];
            } else if (cleanSrcLang.substring(0, 2) in SUBTITLE_LANGUAGE_MAP) {
                langCode = cleanSrcLang.substring(0, 2);
            }
        }
        if (!langCode) {
            const label = element.label || (element.getAttribute && element.getAttribute('label'));
            if (label) {
                langCode = matchSubtitleLabelToLangCode(label);
            }
        }
    }

    // 2. من اسم الملف الأخير أو معاملات اللغة الصريحة فقط (تجنب مسارات المواقع العامة مثل /en/download/)
    let filename = '';
    let parentSegment = '';
    let query = '';
    let hasSubExtension = false;
    try {
        const urlObj = new URL(url, window.location.href);
        query = urlObj.search || '';
        const segments = urlObj.pathname.split('/').filter(Boolean);
        filename = segments.pop() || '';
        parentSegment = segments.pop() || '';
    } catch {
        const raw = String(url || '');
        const cleanUrl = raw.split('?')[0].split('#')[0];
        query = raw.includes('?') ? '?' + raw.split('?')[1].split('#')[0] : '';
        const segments = cleanUrl.split('/').filter(Boolean);
        filename = segments.pop() || '';
        parentSegment = segments.pop() || '';
    }
    const extRegex = /\.(?:srt|vtt|ass|ssa|sub|ttml|dfxp|smi|lrc|webvtt)(?:\.(?:png|jpg|jpeg|webp))?$/i;
    hasSubExtension = extRegex.test(filename);
    const stemOnly = filename.replace(extRegex, '');
    const decodedBase64Stem = tryDecodeBase64SubtitleStem(filename);

    if (!langCode) {
        const queryPatterns = [
            /[&?](?:lang|language|locale|sub_lang|hl)=(ar|en|fr|es|de|it|ru|tr|ja|zh|pt|hi|ko|nl|pl|sv|no|da|fi|el|he|th|vi|id|ms|ro|hu|cs|sk|bg|uk|sr|hr|sl|et|lv|lt|fa|ur|fil|tl|km|ara|eng|kor|fre|fra|spa|ger|deu|ita|rus|tur|jap|jpn|chi|zho|por|hin|dut|nld|pol|swe|nor|dan|fin|gre|ell|heb|tha|vie|ind|may|msa|rum|ron|hun|cze|ces|slo|slk|bul|ukr|srp|cro|slv|est|lav|lit|per|fas|urd|farsi)(?:[-_][a-z0-9]+)?(?:[&#]|$)/i,
            /[&?](?:lang|language|locale|sub_lang|hl)=(arabic|english|french|spanish|german|italian|russian|turkish|japanese|chinese|portuguese|hindi|korean|dutch|polish|swedish|norwegian|danish|finnish|greek|hebrew|thai|vietnamese|indonesian|malay|romanian|hungarian|czech|slovak|bulgarian|ukrainian|serbian|croatian|slovenian|estonian|latvian|lithuanian|persian|farsi|urdu|filipino|tagalog|khmer)(?:[&#]|$)/i
        ];
        // Full language names or 3-letter ISO codes anywhere as a delimited token, OR 2-letter ISO code directly at the end/start of the filename stem (e.g. movie.fa.vtt, sub_ar.srt, fa.vtt)
        const filePatterns = [
            /(?:^|[\/_\-\.])(arabic|english|french|spanish|german|italian|russian|turkish|japanese|chinese|portuguese|hindi|korean|dutch|polish|swedish|norwegian|danish|finnish|greek|hebrew|thai|vietnamese|indonesian|malay|romanian|hungarian|czech|slovak|bulgarian|ukrainian|serbian|croatian|slovenian|estonian|latvian|lithuanian|persian|farsi|urdu|filipino|tagalog|khmer)(?:[\/_\-\.]|$)/i,
            /(?:^|[\/_\-\.])(ara|eng|kor|fre|fra|spa|ger|deu|ita|rus|tur|jap|jpn|chi|zho|por|hin|dut|nld|pol|swe|nor|dan|fin|gre|ell|heb|tha|vie|ind|may|msa|rum|ron|hun|cze|ces|slo|slk|bul|ukr|srp|cro|slv|est|lav|lit|per|fas|urd|fil)(?:[\/_\-\.]|$)/i,
            /(?:^|[_\-\.])(ar|en|fr|es|de|it|ru|tr|ja|zh|pt|hi|ko|nl|pl|sv|no|da|fi|el|he|th|vi|id|ms|ro|hu|cs|sk|bg|uk|sr|hr|sl|et|lv|lt|fa|ur|tl|km)(?:[-_][a-z]{2,4})?$/i
        ];

        for (const pattern of queryPatterns) {
            const match = query.match(pattern);
            if (match) {
                let code = match[1].toLowerCase();
                if (code in LANGUAGE_ALIASES) code = LANGUAGE_ALIASES[code];
                if (code in SUBTITLE_LANGUAGE_MAP) {
                    langCode = code;
                    break;
                }
            }
        }

        if (!langCode) {
            const candidateStems = [stemOnly];
            if (decodedBase64Stem) candidateStems.push(decodedBase64Stem);
            if (hasSubExtension && parentSegment && /^[a-z]{2,12}$/i.test(parentSegment)) {
                candidateStems.push(parentSegment);
            }
            for (const pattern of filePatterns) {
                for (const candidate of candidateStems) {
                    const match = candidate.match(pattern);
                    if (match) {
                        let code = match[1].toLowerCase();
                        if (code in LANGUAGE_ALIASES) code = LANGUAGE_ALIASES[code];
                        if (code in SUBTITLE_LANGUAGE_MAP) {
                            langCode = code;
                            break;
                        }
                    }
                }
                if (langCode) break;
            }
        }
    }

    // 3. من محتوى الترجمة
    if (!langCode && content) {
        const trimmed = content.trim();
        if (trimmed.length > 50) {
            detectedName = detectLanguageFromText(trimmed);
            for (const [code, name] of Object.entries(SUBTITLE_LANGUAGE_MAP)) {
                if (name === detectedName) {
                    langCode = code;
                    break;
                }
            }
        }
    }

    // 4. فحص احتياطي في اسم الملف فقط (وليس مسار الرابط العام)
    if (!langCode) {
        const lowerScope = `${stemOnly} ${query}`.toLowerCase();
        if (lowerScope.includes('arabic') || /(?:^|[\/_\-\.])ar(?:[\/_\-\.]|$)/.test(lowerScope)) {
            langCode = 'ar';
        } else if (lowerScope.includes('english') || /(?:^|[\/_\-\.])en(?:[\/_\-\.]|$)/.test(lowerScope)) {
            langCode = 'en';
        }
    }

    if (langCode && SUBTITLE_LANGUAGE_MAP[langCode]) {
        return '📄 ' + SUBTITLE_LANGUAGE_MAP[langCode];
    } else if (detectedName && detectedName !== 'Unknown Language') {
        return '📄 ' + detectedName;
    } else {
        return '📄 Unknown Language';
    }
}

async function extractMediaLinks() {
    console.log("CONTENT.JS IS RUNNING");
    const pageUrl = window.location.href;
    const readMeta = (selector) => document.querySelector(selector)?.content?.trim() || '';
    const toAbsoluteUrl = (value) => {
        try {
            return value ? new URL(value, window.location.href).href : '';
        } catch {
            return '';
        }
    };
    const findStructuredPoster = () => {
        const findImage = (value) => {
            if (!value) return '';
            if (typeof value === 'string') return toAbsoluteUrl(value);
            if (Array.isArray(value)) return findImage(value[0]);
            if (typeof value === 'object') return toAbsoluteUrl(value.url || value.contentUrl || value.thumbnailUrl);
            return '';
        };
        const scan = (value) => {
            if (!value || typeof value !== 'object') return '';
            if (Array.isArray(value)) {
                for (const item of value) {
                    const found = scan(item);
                    if (found) return found;
                }
                return '';
            }
            const type = value['@type'];
            const types = Array.isArray(type) ? type : [type];
            if (types.some((item) => /movie|videoobject|tvseries|episode/i.test(String(item)))) {
                const found = findImage(value.image || value.thumbnailUrl);
                if (found) return found;
            }
            for (const child of Object.values(value)) {
                const found = scan(child);
                if (found) return found;
            }
            return '';
        };
        for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
            try {
                const found = scan(JSON.parse(script.textContent));
                if (found) return found;
            } catch {
                // تجاهل البيانات المنظمة غير الصالحة في الصفحة.
            }
        }
        return '';
    };
    const findPosterImage = () => {
        const structuredPoster = findStructuredPoster();
        if (structuredPoster) return structuredPoster;
        const playerPoster = document.querySelector('video[poster]')?.getAttribute('poster');
        if (playerPoster) return toAbsoluteUrl(playerPoster);

        const headingText = document.querySelector('h1')?.textContent?.trim().toLowerCase() || '';
        const candidates = Array.from(document.querySelectorAll(
            '[class*="poster" i] img, [class*="cover" i] img, [class*="detail" i] img, [class*="movie" i] img, img'
        ));
        let bestUrl = '';
        let bestScore = 0;
        for (const image of candidates) {
            const source = image.currentSrc || image.src || image.getAttribute('data-src') || image.getAttribute('data-original');
            const url = toAbsoluteUrl(source);
            const hints = `${url} ${image.alt || ''} ${image.className || ''}`.toLowerCase();
            if (!url || url.startsWith('data:') || /logo|icon|auto|download|app|banner|advert/.test(hints)) continue;
            if (image.closest('header, nav, footer')) continue;
            const width = image.naturalWidth || image.width || 0;
            const height = image.naturalHeight || image.height || 0;
            let score = width * height;
            if (height > width) score += 2000000;
            if (image.closest('[class*="poster" i], [class*="cover" i], [class*="detail" i], [class*="movie" i]')) score += 4000000;
            if (headingText && hints.includes(headingText)) score += 5000000;
            if (score > bestScore) {
                bestScore = score;
                bestUrl = url;
            }
        }
        return bestUrl;
    };
    const cleanPageTitle = (raw) => {
        const cleaned = String(raw || '').replace(/^\(\d+\)\s*(?:new\s+messages?!\s*)?/i, '').trim();
        if (/^(?:new\s+messages?!|tt\d{6,10})$/i.test(cleaned)) return '';
        return cleaned;
    };
    const dataSigEl = document.querySelector('[data-sig]');
    const dataSigTitle = dataSigEl
        ? (dataSigEl.getAttribute('data-sig') || '').split('|').map(s => s.trim()).filter(Boolean).join(' - ')
        : '';
    const pageHeading = cleanPageTitle(
        document.querySelector('.ep-float-playing, .cz-ftitle, h1, [class*="detail" i] [class*="title" i], [class*="movie" i] [class*="title" i]')?.textContent?.trim()
    ) || dataSigTitle || '';
    const playerDuration = document.querySelector('video')?.duration;
    const pageMetadata = {
        title: pageHeading || cleanPageTitle(readMeta('meta[property="og:title"]')) || cleanPageTitle(readMeta('meta[name="twitter:title"]')) || cleanPageTitle(document.title) || document.title.trim(),
        thumbnail: findPosterImage() || toAbsoluteUrl(readMeta('meta[property="og:image"]')) || toAbsoluteUrl(readMeta('meta[name="twitter:image"]')),
        duration: Number.isFinite(playerDuration) ? String(Math.round(playerDuration)) : (readMeta('meta[itemprop="duration"]') || readMeta('meta[property="video:duration"]'))
    };
    const links = {
        pageUrl: pageUrl,
        pageMetadata: pageMetadata,
        m3u8: [],
        mpd: [],
        mp4: [],
        subtitles: [],
        referer: pageUrl
    };

    const allLinks = document.querySelectorAll('a[href], source[src], video[src], track[src], track[id^="own:http"], hlsjs-video[src]');
    const uniqueUrls = new Set();

    allLinks.forEach(el => {
        const tag = el.tagName ? el.tagName.toLowerCase() : '';
        let url = '';
        if (tag === 'a') {
            const rawHref = el.getAttribute('href');
            if (!rawHref || !rawHref.trim()) return;
            url = el.href || rawHref;
        } else if (tag === 'track' && (!el.getAttribute('src') || !el.getAttribute('src').trim())) {
            const trackId = el.getAttribute('id') || '';
            if (/^own:https?:\/\//i.test(trackId)) {
                url = trackId.slice(4).trim();
            }
        } else {
            const rawSrc = el.getAttribute('src');
            if (!rawSrc || !rawSrc.trim()) return;
            url = el.src || rawSrc;
        }
        if (!url || url === pageUrl) return;
        if (url.startsWith('javascript:') || url.startsWith('#') || url.startsWith('mailto:')) return;
        if (url.startsWith('/')) {
            url = window.location.origin + url;
        }
        if (url.startsWith('//')) {
            url = window.location.protocol + url;
        }
        if (uniqueUrls.has(url)) return;
        uniqueUrls.add(url);
        if (isNonMediaWikiPageUrl(url)) return;

        if (url.match(/\.m3u8(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i) || (tag === 'hlsjs-video' && url.match(/\.txt(\?|$)/i))) {
            links.m3u8.push({ url: url, type: 'Unknown' });
        } else if (url.match(/\.mpd(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i)) {
            links.mpd.push({ url: url, type: 'Unknown' });
        } else if (isDirectMediaUrl(url)) {
            const cleanedUrl = cleanAndFilterMP4Url(url);
            if (cleanedUrl) {
                links.mp4.push({ url: cleanedUrl, type: classifyByExtension(cleanedUrl) });
            }
        } else if (url.match(/\.(srt|vtt|webvtt|ass|ssa|ttml|dfxp)(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i) || tag === 'track' || isWikiRawSubtitleUrl(url)) {
            links.subtitles.push({ url: url, type: 'subtitle', element: el });
        }
    });

    document.querySelectorAll('video, source, audio, hlsjs-video').forEach(el => {
        const tag = el.tagName ? el.tagName.toLowerCase() : '';
        const rawSrc = el.getAttribute('src');
        const src = (tag === 'video' || tag === 'audio')
            ? (el.currentSrc || (rawSrc && rawSrc.trim() ? (el.src || rawSrc) : ''))
            : (rawSrc && rawSrc.trim() ? (el.src || rawSrc) : '');
        if (src && src !== pageUrl && !uniqueUrls.has(src)) {
            uniqueUrls.add(src);
            if (src.match(/\.m3u8(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i) || (tag === 'hlsjs-video' && src.match(/\.txt(\?|$)/i))) {
                links.m3u8.push({ url: src, type: 'Unknown' });
            } else if (src.match(/\.mpd(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i)) {
                links.mpd.push({ url: src, type: 'Unknown' });
            } else if (isDirectMediaUrl(src)) {
                const cleanedSrc = cleanAndFilterMP4Url(src);
                if (cleanedSrc) {
                    links.mp4.push({ url: cleanedSrc, type: classifyByExtension(cleanedSrc) });
                }
            } else if (src.startsWith('blob:')) {
                links.mp4.push({ url: src, type: 'Blob / MediaSource Stream', isBlob: true });
            } else if (src.match(/\.(srt|vtt|webvtt|ass|ssa|ttml|dfxp)(?:\.(?:png|jpg|jpeg|webp))?(\?|$)/i)) {
                links.subtitles.push({ url: src, type: 'subtitle', element: null });
            }
        } else if (el.srcObject && !uniqueUrls.has('live-mediastream')) {
            uniqueUrls.add('live-mediastream');
            links.mp4.push({ url: window.location.href, type: 'Live WebRTC / MediaStream', isStream: true });
        }
    });

    const hasDrm = Array.from(document.querySelectorAll('video')).some(v => v.mediaKeys != null);
    if (hasDrm) {
        links.drmDetected = true;
    }

    const pageHtml = document.documentElement.innerHTML;
    const patterns = [
        /https?:\/\/[^\s"']+\.m3u8[^\s"']*/gi,
        /https?:\/\/[^\s"']+\.mpd[^\s"']*/gi,
        /https?:\/\/[^\s"']+\.(mp4|m4v|mov|mkv|webm|avi|flv|wmv|mpeg|mpg|ogv|3gp|3g2|m4a|m4b|mp3|aac|ac3|eac3|flac|ogg|oga|opus|wav|wma|aiff|alac|amr|ape)[^\s"']*/gi,
        /https?:\/\/[^\s"']+\.(srt|vtt|ass|ssa)[^\s"']*/gi
    ];
    patterns.forEach(pattern => {
        const matches = pageHtml.match(pattern);
        if (matches) {
            matches.forEach(url => {
                if (!uniqueUrls.has(url)) {
                    uniqueUrls.add(url);
                    if (isNonMediaWikiPageUrl(url)) return;
                    if (url.match(/\.m3u8(\?|$)/i)) {
                        links.m3u8.push({ url: url, type: 'Unknown' });
                    } else if (url.match(/\.mpd(\?|$)/i)) {
                        links.mpd.push({ url: url, type: 'Unknown' });
                    } else if (isDirectMediaUrl(url)) {
                        const cleanedUrl = cleanAndFilterMP4Url(url);
                        if (cleanedUrl) {
                            links.mp4.push({ url: cleanedUrl, type: classifyByExtension(cleanedUrl) });
                        }
                    } else if (url.match(/\.(srt|vtt|ass|ssa)(\?|$)/i) || isWikiRawSubtitleUrl(url)) {
                        links.subtitles.push({ url: url, type: 'subtitle', element: null });
                    }
                }
            });
        }
    });

    const manifestItems = [
        ...links.m3u8,
        ...links.mpd,
        ...links.mp4.filter(item => !item.isBlob && !item.isStream)
    ];
    if (manifestItems.length > 0) {
        try {
            const response = await chrome.runtime.sendMessage({
                action: 'analyzeManifests',
                items: manifestItems
            });
            if (response && response.results) {
                const resultMap = {};
                response.results.forEach(result => {
                    resultMap[result.url] = result;
                });

                links.m3u8.forEach(item => {
                    if (resultMap[item.url]) {
                        item.type = resultMap[item.url].type;
                        item.quality = resultMap[item.url].quality;
                    }
                });

                links.mpd.forEach(item => {
                    if (resultMap[item.url]) {
                        item.type = resultMap[item.url].type;
                        item.quality = resultMap[item.url].quality;
                    }
                });

                links.mp4.forEach(item => {
                    if (resultMap[item.url]) {
                        item.type = resultMap[item.url].type;
                        item.quality = resultMap[item.url].quality;
                    }
                });
            }
        } catch (error) {
            console.warn('Failed to analyze manifests via background:', error);
        }
    }

    links.subtitles = links.subtitles.filter(sub => !isThumbnailSubtitleUrl(sub.url));
    if (links.subtitles.length > 0) {
        // مصفوفة مخصصة لترتيب وفحص روابط الترجمات المكتشفة في الصفحة لتجنب ظهور Unknown بالتتابع
        const shouldPrefetchKnownHttp = links.subtitles.length <= 20;
        const subtitlePromises = links.subtitles.map(async (sub, index) => {
            let languageDisplay = detectSubtitleLanguage(sub.url, sub.element, null);
            const hasCached = Boolean(getCachedSubtitleText(sub.url));
            const isLocalBlob = /^blob:https?:/i.test(sub.url);
            const needContentFetch = (languageDisplay === '📄 Unknown Language')
                || (!hasCached && isLocalBlob)
                || (!hasCached && shouldPrefetchKnownHttp && /^https?:/i.test(sub.url));
            if (needContentFetch) {
                const content = await fetchSubtitleContent(sub.url);
                if (content) {
                    if (isSpriteVttContent(content)) {
                        sub._isSprite = true;
                        return;
                    }
                    if (languageDisplay === '📄 Unknown Language') {
                        languageDisplay = detectSubtitleLanguage(sub.url, null, content);
                    }
                }
            }
            
            sub.type = languageDisplay;
            sub.language = languageDisplay;
        });
        await Promise.all(subtitlePromises);
        links.subtitles = links.subtitles.filter(sub => !sub._isSprite);
    }

    links.mp4.forEach(item => {
        if (item.isBlob || item.isStream) return;
        const cleanedUrl = cleanAndFilterMP4Url(item.url);
        if (cleanedUrl) {
            item.url = cleanedUrl;
            if (!item.type || item.type === 'Unknown' || item.type === '❓ Unknown') {
                item.type = classifyByExtension(cleanedUrl);
            }
        }
    });

    links.m3u8 = uniqueByUrl(links.m3u8);
    links.mpd = uniqueByUrl(links.mpd);
    links.mp4 = uniqueByUrl(links.mp4);
    links.subtitles = uniqueByUrl(links.subtitles);
    setKnownSubtitlesList(links.subtitles);

    const activeSub = detectActiveSubtitleTrack(links.subtitles, { liveOnly: true });
    if (activeSub) {
        links.activeSubtitleUrl = activeSub;
        setCurrentActiveSubtitleUrl(activeSub);
    } else if (currentDetectedActiveSubtitleUrl) {
        links.activeSubtitleUrl = currentDetectedActiveSubtitleUrl;
    }

    return links;
}

function collectAllVideos(root = document, found = []) {
    if (!root || !root.querySelectorAll) return found;
    try {
        for (const v of root.querySelectorAll('video')) {
            found.push(v);
        }
        for (const el of root.querySelectorAll('*')) {
            if (el.shadowRoot) {
                collectAllVideos(el.shadowRoot, found);
            }
        }
    } catch {}
    return found;
}

function getActivePlaybackVideo() {
    const videos = collectAllVideos(document, []);
    if (videos.length === 0) return null;
    return videos.find(v => !v.paused && Number.isFinite(v.currentTime) && v.currentTime > 0)
        || videos.find(v => Number.isFinite(v.currentTime) && v.currentTime > 0)
        || videos[0];
}

function isVisibleSubtitleCueElement(el, strictNoMenu = false) {
    if (!el || !(el instanceof Element)) return false;
    if (
        el.closest('#bme-capsule-overlay')
        || el.closest('#bme-capsule-host')
        || el.closest('.bme-capsule-host')
        || el.closest('[data-browser-media-extractor-overlay]')
        || el.closest('[data-bme-download-intercept-host]')
    ) return false;
    if (el.closest('button, a, input, select, option, textarea, [role="menu"], [role="menuitem"], [role="listbox"], [role="option"]')) {
        return false;
    }
    if (strictNoMenu && el.closest('[class*="menu" i], [class*="panel" i], [class*="list" i], [class*="popover" i], [class*="dropdown" i], [class*="setting" i], [class*="control" i]')) {
        return false;
    }
    try {
        const style = window.getComputedStyle(el);
        if (!style || style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') <= 0.01) {
            return false;
        }
        const rect = el.getBoundingClientRect();
        if (!rect || rect.width < 4 || rect.height < 4) return false;
    } catch {}
    return true;
}

function isPlausibleCueText(text) {
    if (!text) return false;
    const cleaned = String(text).replace(/\s+/g, ' ').trim();
    if (cleaned.length < 2 || cleaned.length > 400) return false;
    if (/^(?:subtitles?|captions?|cc|off|none|auto|arabic|english|french|spanish|german|turkish|russian|settings?|audio|video|quality|speed|hd|sd|4k|1080p|720p|480p|360p|play|pause|mute|fullscreen)$/i.test(cleaned)) {
        return false;
    }
    if (/^\d{1,2}:\d{2}(?::\d{2})?(?:\s*\/\s*\d{1,2}:\d{2}(?::\d{2})?)?$/.test(cleaned)) {
        return false;
    }
    return true;
}

function findOnScreenSubtitleCueText() {
    const specificSelectors = [
        '.art-subtitle',
        '.dplayer-subtitle',
        '.vjs-text-track-display',
        '.vjs-text-track-cue',
        '.plyr__captions',
        '.plyr__caption',
        '.jw-text-track-cue',
        '.jw-captions',
        '.jw-subtitles',
        '.subtitles-container',
        '.subtitles-caption',
        '.caption-segment',
        '#video-caption',
        '.BILI-SUBTITLEX-ASS-box',
        '.player-mobile-ass-subtitle',
        '.player-mobile-subtitle',
        '.subtitle-wrap',
        '.subtitle-group',
        '[class*="subtitle-text" i]',
        '[class*="subtitle_text" i]',
        '[class*="subtitles-text" i]',
        '[class*="caption-text" i]',
        '[class*="player-subtitle" i]',
        '[data-part="cue"]',
        '[data-part="captions"]',
        'div.text-white.absolute.w-full.flex.flex-col.items-center p'
    ];
    for (const sel of specificSelectors) {
        const els = document.querySelectorAll(sel);
        for (const el of els) {
            if (!isVisibleSubtitleCueElement(el, false)) continue;
            const text = (el.innerText || el.textContent || '').trim();
            if (isPlausibleCueText(text)) {
                return text;
            }
        }
    }

    const broadSelectors = [
        '[class*="subtitle" i]',
        '[class*="caption" i]',
        '[class*="cue" i]'
    ];
    for (const sel of broadSelectors) {
        const els = document.querySelectorAll(sel);
        for (const el of els) {
            if (!isVisibleSubtitleCueElement(el, true)) continue;
            const text = (el.innerText || el.textContent || '').trim();
            if (isPlausibleCueText(text)) {
                return text;
            }
        }
    }

    // Fallback for players with utility classes (e.g. Tailwind) overlaying text over the bottom half of the video
    try {
        const video = getActivePlaybackVideo();
        if (video) {
            const vRect = video.getBoundingClientRect();
            if (vRect && vRect.width >= 200 && vRect.height >= 120) {
                let container = video.parentElement;
                for (let depth = 0; depth < 3 && container && container.parentElement && container.parentElement !== document.body; depth++) {
                    const pRect = container.parentElement.getBoundingClientRect();
                    if (pRect.width <= vRect.width * 1.15 && pRect.height <= vRect.height * 1.15) {
                        container = container.parentElement;
                    } else {
                        break;
                    }
                }
                if (container) {
                    const videoCenterX = vRect.left + (vRect.width / 2);
                    const minTop = vRect.top + (vRect.height * 0.50);
                    const maxBottom = vRect.bottom - 16;
                    let bestText = '';
                    let bestDist = Infinity;
                    for (const el of container.querySelectorAll('span, p, div')) {
                        if (el === video || el.contains(video)) continue;
                        if (el.children && el.children.length > 2) continue;
                        if (!isVisibleSubtitleCueElement(el, true)) continue;
                        const rect = el.getBoundingClientRect();
                        if (rect.top < minTop || rect.bottom > maxBottom) continue;
                        if (rect.left < vRect.left - 8 || rect.right > vRect.right + 8) continue;
                        if (rect.height > vRect.height * 0.35) continue;
                        const text = (el.innerText || el.textContent || '').trim();
                        if (!isPlausibleCueText(text)) continue;
                        const centerDist = Math.abs((rect.left + rect.width / 2) - videoCenterX);
                        if (centerDist <= vRect.width * 0.25 && centerDist < bestDist) {
                            bestDist = centerDist;
                            bestText = text;
                        }
                    }
                    if (bestText) return bestText;
                }
            }
        }
    } catch {}

    return '';
}

function normalizeTextForSubtitleMatch(text) {
    if (!text) return '';
    return String(text)
        .replace(/\{[^}]*\}/g, ' ')
        .replace(/<[^>]+>/g, ' ')
        .replace(/[\u064B-\u065F\u0670\u0640]/g, '')
        .replace(/[أإآ]/g, 'ا')
        .replace(/[ة]/g, 'ه')
        .replace(/[ىی]/g, 'ي')
        .replace(/[ئ]/g, 'ي')
        .replace(/[ؤ]/g, 'و')
        .replace(/[ک]/g, 'ك')
        .replace(/[^\p{L}\p{N}]+/gu, ' ')
        .replace(/\s+/g, ' ')
        .trim()
        .toLowerCase();
}

function normalizeWordsForMatching(text) {
    const normalized = normalizeTextForSubtitleMatch(text);
    if (!normalized) return [];
    const tokens = normalized.split(' ').filter(Boolean);
    const longWords = tokens.filter(w => w.length >= 3);
    if (longWords.length >= 2) return longWords;
    const medWords = tokens.filter(w => w.length >= 2);
    if (medWords.length > 0) return medWords;
    return normalized.length >= 2 ? [normalized] : [];
}

function parseSubtitleTimestampToSeconds(rawTs) {
    if (!rawTs) return NaN;
    const clean = String(rawTs).trim().replace(',', '.').replace(/s$/i, '');
    const parts = clean.split(':');
    if (parts.length === 3) {
        const h = parseFloat(parts[0]);
        const m = parseFloat(parts[1]);
        const s = parseFloat(parts[2]);
        return (Number.isFinite(h) && Number.isFinite(m) && Number.isFinite(s)) ? (h * 3600 + m * 60 + s) : NaN;
    }
    if (parts.length === 2) {
        const m = parseFloat(parts[0]);
        const s = parseFloat(parts[1]);
        return (Number.isFinite(m) && Number.isFinite(s)) ? (m * 60 + s) : NaN;
    }
    const sec = parseFloat(clean);
    return Number.isFinite(sec) ? sec : NaN;
}

function getIndexedSubtitleForMatching(url, rawText) {
    const cacheKey = normalizeSubtitleUrlForComparison(url) || url;
    if (subtitleNormalizedCache.has(cacheKey)) {
        return subtitleNormalizedCache.get(cacheKey);
    }
    const cleanText = String(rawText || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    const cues = [];
    if (/-->/.test(cleanText)) {
        const blocks = cleanText.split(/\n\s*\n/);
        for (const block of blocks) {
            const lines = block.split('\n').map(l => l.trim()).filter(Boolean);
            const timeIdx = lines.findIndex(l => l.includes('-->'));
            if (timeIdx === -1) continue;
            const m = /((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{1,3})\s*-->\s*((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{1,3})/.exec(lines[timeIdx]);
            if (!m) continue;
            const start = parseSubtitleTimestampToSeconds(m[1]);
            const end = parseSubtitleTimestampToSeconds(m[2]);
            const normBody = normalizeTextForSubtitleMatch(lines.slice(timeIdx + 1).join(' '));
            if (Number.isFinite(start) && Number.isFinite(end) && normBody) {
                cues.push({ start, end, text: normBody });
            }
        }
    } else if (/^dialogue\s*:/im.test(cleanText)) {
        for (const rawLine of cleanText.split('\n')) {
            if (!/^dialogue\s*:/i.test(rawLine.trim())) continue;
            const parts = rawLine.replace(/^dialogue\s*:\s*/i, '').split(',');
            if (parts.length >= 10) {
                const start = parseSubtitleTimestampToSeconds(parts[1]);
                const end = parseSubtitleTimestampToSeconds(parts[2]);
                const body = parts.slice(9).join(',').replace(/\\N|\\n/g, ' ');
                const normBody = normalizeTextForSubtitleMatch(body);
                if (Number.isFinite(start) && Number.isFinite(end) && normBody) {
                    cues.push({ start, end, text: normBody });
                }
            }
        }
    }
    const indexed = {
        normalizedFull: normalizeTextForSubtitleMatch(cleanText),
        cues
    };
    subtitleNormalizedCache.set(cacheKey, indexed);
    return indexed;
}

function matchCueTextToSubtitle(cueText, subtitlesList = [], videoTimeSeconds = NaN) {
    const normalizedCue = normalizeTextForSubtitleMatch(cueText);
    const cueWords = normalizeWordsForMatching(cueText);
    if (!normalizedCue || normalizedCue.length < 2 || cueWords.length === 0) return '';

    const hasVideoTime = Number.isFinite(videoTimeSeconds) && videoTimeSeconds > 0;
    let bestMatchUrl = '';
    let bestScore = 0;

    for (const item of subtitlesList || []) {
        const url = (item && item.url) ? item.url : item;
        if (!url || isThumbnailSubtitleUrl(url)) continue;
        const cachedText = getCachedSubtitleText(url);
        if (!cachedText) continue;

        const indexed = getIndexedSubtitleForMatching(url, cachedText);
        let score = 0;

        if (hasVideoTime && indexed.cues.length > 0) {
            const winStart = videoTimeSeconds - 20;
            const winEnd = videoTimeSeconds + 20;
            let windowTextParts = [];
            let exactWindowHit = false;
            for (const cue of indexed.cues) {
                if (cue.end < winStart || cue.start > winEnd) continue;
                windowTextParts.push(cue.text);
                if (
                    cue.text === normalizedCue
                    || (normalizedCue.length >= 4 && cue.text.includes(normalizedCue))
                    || (cue.text.length >= 4 && normalizedCue.includes(cue.text))
                ) {
                    exactWindowHit = true;
                }
            }
            if (exactWindowHit) {
                score += 1000 + normalizedCue.length;
            } else if (windowTextParts.length > 0) {
                const windowJoined = windowTextParts.join(' ');
                let windowWordHits = 0;
                for (const word of cueWords) {
                    if (windowJoined.includes(word)) windowWordHits++;
                }
                if (windowWordHits >= Math.min(2, cueWords.length) && (cueWords.length > 1 || cueWords[0].length >= 4)) {
                    score += 200 + (windowWordHits * 40);
                }
            }
        }

        if (normalizedCue.length >= 4 && indexed.normalizedFull.includes(normalizedCue)) {
            score += 120 + normalizedCue.length;
        }

        let wholeHits = 0;
        for (const word of cueWords) {
            if (indexed.normalizedFull.includes(word)) {
                wholeHits++;
            }
        }
        if (wholeHits >= Math.min(2, cueWords.length) && (cueWords.length > 1 || cueWords[0].length >= 4)) {
            score += wholeHits * 10;
        }

        if (score > bestScore) {
            bestScore = score;
            bestMatchUrl = url;
        }
    }

    return bestMatchUrl;
}

function findActiveSubtitleFromPlayerMenu(subtitlesList = []) {
    const activeEls = document.querySelectorAll(
        '[class*="subtitle" i] [class*="active" i], ' +
        '[class*="caption" i] [class*="active" i], ' +
        '[class*="subtitle" i] [class*="selected" i], ' +
        '[class*="caption" i] [class*="selected" i], ' +
        '[class*="subtitle" i] [aria-selected="true"], ' +
        '[class*="caption" i] [aria-selected="true"]'
    );
    for (const el of activeEls) {
        if (el.closest('#bme-capsule-overlay') || el.closest('#bme-capsule-host') || el.closest('[data-browser-media-extractor-overlay]')) continue;
        const dataUrl = el.getAttribute('data-url') || el.getAttribute('data-src') || el.getAttribute('url') || '';
        if (dataUrl) {
            for (const sub of subtitlesList) {
                const subUrl = (sub && sub.url) ? sub.url : sub;
                if (isSameSubtitleUrl(subUrl, dataUrl)) return subUrl;
            }
        }
    }
    return '';
}

function isUsableTrackElementSrc(src) {
    if (!src || typeof src !== 'string') return false;
    if (src.startsWith('data:') || isThumbnailSubtitleUrl(src)) return false;
    return /^(?:https?:|blob:https?:)/i.test(src);
}

function resolveUrlForTrackElement(elSrc, track, video, effectiveList) {
    if (!isUsableTrackElementSrc(elSrc)) return '';
    if (!elSrc.startsWith('blob:')) {
        return elSrc;
    }
    if (Array.isArray(effectiveList) && effectiveList.some(sub => isSameSubtitleUrl((sub && sub.url) ? sub.url : sub, elSrc))) {
        return elSrc;
    }
    if (track && track.activeCues && track.activeCues.length > 0 && Array.isArray(effectiveList) && effectiveList.length > 0) {
        const cueStr = Array.from(track.activeCues).map(c => c.text || '').join(' ').trim();
        if (cueStr) {
            const matched = matchCueTextToSubtitle(cueStr, effectiveList, video ? video.currentTime : NaN);
            if (matched) return matched;
        }
    }
    return elSrc;
}

function resolveActiveTrackObject(t, v, effectiveList) {
    const trackEls = v.querySelectorAll('track');
    for (const el of trackEls) {
        if (el.track === t && el.src && isUsableTrackElementSrc(el.src)) {
            const resolved = resolveUrlForTrackElement(el.src, t, v, effectiveList);
            if (resolved) return resolved;
        }
    }
    const matchingTrackEls = Array.from(trackEls).filter(
        el => el.src && isUsableTrackElementSrc(el.src) && (
            (t.label && el.label === t.label) ||
            (t.language && el.srclang === t.language)
        )
    );
    if (matchingTrackEls.length === 1) {
        const resolved = resolveUrlForTrackElement(matchingTrackEls[0].src, t, v, effectiveList);
        if (resolved) return resolved;
    }

    let byLang = [];
    if (Array.isArray(effectiveList) && effectiveList.length > 0 && (t.language || t.label)) {
        const rawCode = String(t.language || '').toLowerCase().split(/[-_]/)[0];
        const resolvedCode = LANGUAGE_ALIASES[rawCode] || rawCode;
        const targetLangName = (
            SUBTITLE_LANGUAGE_MAP[resolvedCode]
            || SUBTITLE_LANGUAGE_MAP[LANGUAGE_ALIASES[String(t.label || '').toLowerCase().trim()]]
            || String(t.label || '').trim()
        ).toLowerCase();
        if (targetLangName) {
            byLang = effectiveList.filter(sub => {
                const subType = String((sub && (sub.type || sub.language)) || '').toLowerCase();
                const subUrl = String((sub && sub.url) || sub || '').toLowerCase();
                return (subType && subType.includes(targetLangName))
                    || (resolvedCode && new RegExp(`(?:^|[\\/_\\-.=])${resolvedCode}(?:[\\/_\\-.&]|$)`, 'i').test(subUrl));
            });
            if (byLang.length === 1) {
                return (byLang[0] && byLang[0].url) ? byLang[0].url : byLang[0];
            }
        }
    }

    if (t.activeCues && t.activeCues.length > 0) {
        const cueStr = Array.from(t.activeCues).map(c => c.text || '').join(' ').trim();
        if (cueStr) {
            const narrowedMatch = byLang.length > 0 ? matchCueTextToSubtitle(cueStr, byLang, v.currentTime) : '';
            if (narrowedMatch) return narrowedMatch;
            const matched = matchCueTextToSubtitle(cueStr, effectiveList, v.currentTime);
            if (matched) return matched;
        }
    }
    return '';
}

function isSubtitleOrCaptionTrack(t) {
    if (!t) return false;
    const kind = String(t.kind || '').toLowerCase();
    return !kind || kind === 'subtitles' || kind === 'captions';
}

function detectActiveSubtitleTrack(subtitlesList = [], options = {}) {
    const effectiveList = (Array.isArray(subtitlesList) && subtitlesList.length > 0)
        ? subtitlesList
        : lastKnownSubtitlesList;
    const liveOnly = Boolean(options && options.liveOnly);

    try {
        const videos = collectAllVideos(document, []);
        // 1. Native showing textTracks
        for (const v of videos) {
            if (!v.textTracks) continue;
            for (let i = 0; i < v.textTracks.length; i++) {
                const t = v.textTracks[i];
                if (t.mode === 'showing' && isSubtitleOrCaptionTrack(t)) {
                    const resolved = resolveActiveTrackObject(t, v, effectiveList);
                    if (resolved) return resolved;
                }
            }
        }

        // 2. Hidden textTracks used by custom-rendered players (e.g. Plyr, Video.js, Vidstack, React players)
        const onScreenNorm = normalizeTextForSubtitleMatch(findOnScreenSubtitleCueText());
        for (const v of videos) {
            if (!v.textTracks) continue;
            const hiddenTracks = [];
            for (let i = 0; i < v.textTracks.length; i++) {
                const t = v.textTracks[i];
                if (t.mode === 'hidden' && isSubtitleOrCaptionTrack(t)) {
                    hiddenTracks.push(t);
                }
            }
            if (hiddenTracks.length === 1) {
                const resolved = resolveActiveTrackObject(hiddenTracks[0], v, effectiveList);
                if (resolved) return resolved;
            } else if (hiddenTracks.length > 1 && onScreenNorm) {
                for (const t of hiddenTracks) {
                    if (!t.activeCues || t.activeCues.length === 0) continue;
                    const cueNorm = normalizeTextForSubtitleMatch(Array.from(t.activeCues).map(c => c.text || '').join(' '));
                    if (cueNorm && (cueNorm === onScreenNorm || cueNorm.includes(onScreenNorm) || onScreenNorm.includes(cueNorm))) {
                        const resolved = resolveActiveTrackObject(t, v, effectiveList);
                        if (resolved) return resolved;
                    }
                }
            }
        }
    } catch {}

    // 3. Active item in player subtitle menu
    try {
        const menuUrl = findActiveSubtitleFromPlayerMenu(effectiveList);
        if (menuUrl) return menuUrl;
    } catch {}

    // 4. Live on-screen cue text matching (runs BEFORE stale cached activeSubtitleUrl)
    try {
        const cueText = findOnScreenSubtitleCueText();
        if (cueText) {
            const activeVideo = getActivePlaybackVideo();
            const matched = matchCueTextToSubtitle(cueText, effectiveList, activeVideo ? activeVideo.currentTime : NaN);
            if (matched) return matched;
        }
    } catch {}

    // 5. Fallback to previously detected active subtitle (when live detection is quiet, e.g. silent scene)
    if (!liveOnly && currentDetectedActiveSubtitleUrl) {
        if (Array.isArray(effectiveList) && effectiveList.length > 0) {
            const matchedExisting = effectiveList.find(sub => {
                const subUrl = (sub && sub.url) ? sub.url : sub;
                return isSameSubtitleUrl(subUrl, currentDetectedActiveSubtitleUrl);
            });
            if (matchedExisting) {
                return (matchedExisting && matchedExisting.url) ? matchedExisting.url : matchedExisting;
            }
        }
        return currentDetectedActiveSubtitleUrl;
    }

    return '';
}

function detectCueLanguageHints(cueText) {
    if (!cueText) return [];
    const detected = detectLanguageFromText(cueText);
    if (detected && detected !== 'Unknown Language') {
        if (detected === 'Arabic' || detected === 'Persian' || detected === 'Urdu') {
            return [detected, 'Arabic', 'Persian', 'Urdu'];
        }
        return [detected];
    }
    const str = String(cueText);
    if (/[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/.test(str)) return ['Arabic', 'Persian', 'Urdu'];
    if (/[\u0400-\u04FF]/.test(str)) return ['Russian', 'Ukrainian', 'Bulgarian', 'Serbian'];
    if (/[\u0590-\u05FF]/.test(str)) return ['Hebrew'];
    if (/[\uAC00-\uD7AF]/.test(str)) return ['Korean'];
    if (/[\u3040-\u30FF]/.test(str)) return ['Japanese'];
    if (/[\u4E00-\u9FFF]/.test(str)) return ['Chinese'];
    if (/[\u0370-\u03FF]/.test(str)) return ['Greek'];
    if (/[\u0E00-\u0E7F]/.test(str)) return ['Thai'];
    if (/[\u0900-\u097F]/.test(str)) return ['Hindi'];
    return [];
}

function getLiveCueTextForMatching() {
    try {
        const videos = collectAllVideos(document, []);
        for (const v of videos) {
            if (!v.textTracks) continue;
            for (let i = 0; i < v.textTracks.length; i++) {
                const t = v.textTracks[i];
                if ((t.mode === 'showing' || t.mode === 'hidden') && isSubtitleOrCaptionTrack(t) && t.activeCues && t.activeCues.length > 0) {
                    const cueStr = Array.from(t.activeCues).map(c => c.text || '').join(' ').trim();
                    if (isPlausibleCueText(cueStr)) return cueStr;
                }
            }
        }
    } catch {}
    return findOnScreenSubtitleCueText();
}

async function resolveActiveSubtitleByCueAsync(subtitlesList = []) {
    const effectiveList = (Array.isArray(subtitlesList) && subtitlesList.length > 0)
        ? subtitlesList
        : lastKnownSubtitlesList;
    if (Array.isArray(subtitlesList) && subtitlesList.length > 0) {
        setKnownSubtitlesList(subtitlesList);
    }

    const immediate = detectActiveSubtitleTrack(effectiveList, { liveOnly: true });
    if (immediate) {
        setCurrentActiveSubtitleUrl(immediate);
        return immediate;
    }

    if (!Array.isArray(effectiveList) || effectiveList.length === 0) return '';
    if (activeCueResolvePromise) return activeCueResolvePromise;

    activeCueResolvePromise = (async () => {
        try {
            const cueText = getLiveCueTextForMatching();
            if (!cueText) return '';
            const activeVideo = getActivePlaybackVideo();
            const videoTime = activeVideo ? activeVideo.currentTime : NaN;

            const alreadyCachedMatch = matchCueTextToSubtitle(cueText, effectiveList, videoTime);
            if (alreadyCachedMatch) {
                setCurrentActiveSubtitleUrl(alreadyCachedMatch);
                return alreadyCachedMatch;
            }

            // Narrow candidates to only the language/script matching the visible cue text (avoid fetching all 135 languages)
            const langHints = detectCueLanguageHints(cueText).map(l => l.toLowerCase());
            let candidates = effectiveList;
            if (langHints.length > 0) {
                const narrowed = effectiveList.filter(sub => {
                    const url = (sub && sub.url) ? sub.url : sub;
                    const label = String((sub && (sub.type || sub.language)) || '').toLowerCase();
                    if (!label || label.includes('unknown') || label === 'subtitle' || String(url).startsWith('blob:')) {
                        return true;
                    }
                    return langHints.some(hint => label.includes(hint));
                });
                if (narrowed.length > 0) candidates = narrowed;
            } else if (effectiveList.length > 16) {
                // Unknown Latin short cue on a huge list: only inspect local blob tracks + already-cached tracks
                candidates = effectiveList.filter(sub => {
                    const url = (sub && sub.url) ? sub.url : sub;
                    return /^blob:https?:/i.test(String(url)) || Boolean(getCachedSubtitleText(url));
                });
            }

            const toFetch = [];
            let httpFetchCount = 0;
            for (const sub of candidates) {
                const url = (sub && sub.url) ? sub.url : sub;
                if (!url || isThumbnailSubtitleUrl(url) || getCachedSubtitleText(url) || failedSubtitleFetchUrls.has(url)) continue;
                if (/^blob:https?:/i.test(url)) {
                    toFetch.push(url);
                } else if (/^https?:/i.test(url) && httpFetchCount < 16) {
                    httpFetchCount++;
                    toFetch.push(url);
                }
            }

            if (toFetch.length > 0) {
                await Promise.all(toFetch.map(async (url) => {
                    try {
                        if (/^https?:/i.test(url)) {
                            await markInternalProbedSubtitleUrl(url);
                        }
                        const res = await fetch(url, { signal: AbortSignal.timeout(4000) });
                        if (!res.ok) {
                            failedSubtitleFetchUrls.add(url);
                            return;
                        }
                        const text = await res.text();
                        if (text && !isSpriteVttContent(text)) {
                            cacheSubtitleText(url, text);
                        }
                    } catch {
                        failedSubtitleFetchUrls.add(url);
                    }
                }));
            }

            const matched = matchCueTextToSubtitle(cueText, candidates, videoTime)
                || matchCueTextToSubtitle(cueText, effectiveList, videoTime);
            if (matched) {
                setCurrentActiveSubtitleUrl(matched);
                return matched;
            }
            return '';
        } finally {
            activeCueResolvePromise = null;
        }
    })();

    return activeCueResolvePromise;
}

const DIRECT_MEDIA_EXTENSIONS = new Set([
    '3g2', '3gp', 'aac', 'ac3', 'aiff', 'alac', 'amr', 'ape', 'avi',
    'eac3', 'f4v', 'flac', 'flv', 'm4a', 'm4b', 'm4v', 'mka', 'mkv',
    'mov', 'mp3', 'mp4', 'mpeg', 'mpg', 'oga', 'ogm', 'ogv', 'ogg',
    'opus', 'wav', 'webm', 'wma', 'wmv'
]);
const AUDIO_MEDIA_EXTENSIONS = new Set([
    'aac', 'ac3', 'aiff', 'alac', 'amr', 'ape', 'eac3', 'flac', 'm4a',
    'm4b', 'mka', 'mp3', 'oga', 'ogg', 'opus', 'wav', 'wma'
]);
const VIDEO_MEDIA_EXTENSIONS = new Set([
    '3g2', '3gp', 'avi', 'f4v', 'flv', 'm4v', 'mkv', 'mov', 'mp4',
    'mpeg', 'mpg', 'ogm', 'ogv', 'webm', 'wmv'
]);
const SUBTITLE_MEDIA_EXTENSIONS = new Set([
    'ass', 'dfxp', 'lrc', 'smi', 'srt', 'ssa', 'ttml', 'vtt', 'webvtt'
]);

function isNonMediaWikiPageUrl(url) {
    if (!url) return false;
    try {
        const parsed = new URL(url, window.location.href);
        let decodedPath = parsed.pathname || '';
        try { decodedPath = decodeURIComponent(decodedPath); } catch {}
        if (/^\/wiki\/(?:File|Special|TimedText|Category|Help|Talk|File_talk|Commons|Wikipedia|MediaWiki):/i.test(decodedPath)) {
            return true;
        }
        if (/\/w\/index\.php$/i.test(decodedPath)) {
            const action = (parsed.searchParams.get('action') || '').toLowerCase();
            if (action !== 'raw') return true;
        }
        const host = (parsed.hostname || '').toLowerCase();
        const pathLower = decodedPath.toLowerCase();
        if (
            /(?:^|\.)(?:metrics\.brightcove\.com|google-analytics\.com|analytics\.google\.com|doubleclick\.net|googlesyndication\.com|googletagmanager\.com|sentry\.io|datadoghq\.com|nr-data\.net|newrelic\.com|conviva\.com|litix\.io|jwpltx\.com|scorecardresearch\.com|quantserve\.com|chartbeat\.net|hotjar\.com|clarity\.ms)$/i.test(host)
            || /\/(?:v\d+\/)?(?:tracker|telemetry|beacon|analytics|metrics)(?:\/|$)/i.test(pathLower)
            || ((host === 'static.a-ads.com' || host.endsWith('.a-ads.com')) && pathLower.startsWith('/a-ads-video-banners/'))
            || ((host === 'www.youtube.com' || host === 'youtube.com') && pathLower.startsWith('/s/search/audio/'))
        ) {
            return true;
        }
    } catch {}
    return false;
}

function isWikiRawSubtitleUrl(url) {
    if (!url) return false;
    try {
        const parsed = new URL(url, window.location.href);
        if (!/\/w\/index\.php$/i.test(parsed.pathname || '')) return false;
        if ((parsed.searchParams.get('action') || '').toLowerCase() !== 'raw') return false;
        const title = String(parsed.searchParams.get('title') || '').trim();
        const match = title.match(/\.([a-z0-9]{2,8})$/i);
        return Boolean(match && SUBTITLE_MEDIA_EXTENSIONS.has(match[1].toLowerCase()));
    } catch {
        return false;
    }
}

function getMediaExtension(url) {
    try {
        const pathname = new URL(url, window.location.href).pathname;
        const match = pathname.match(/\.([a-z0-9]{2,8})$/i);
        return match ? match[1].toLowerCase() : '';
    } catch {
        return '';
    }
}

function isDirectMediaUrl(url) {
    return DIRECT_MEDIA_EXTENSIONS.has(getMediaExtension(url));
}

function classifyByExtension(url) {
    const extension = getMediaExtension(url);
    const lowerUrl = String(url || '').toLowerCase();
    if (AUDIO_MEDIA_EXTENSIONS.has(extension)) {
        return '🎵 Audio Only';
    }
    if (lowerUrl.includes('/audio/') || lowerUrl.includes('audio_') || lowerUrl.includes('audio-') || lowerUrl.includes('audio.')) {
        return '🎵 Audio Only';
    }
    if (lowerUrl.includes('/video/') || lowerUrl.includes('video_') || lowerUrl.includes('video-') || lowerUrl.includes('video.')) {
        return '🎥 Video Only';
    }
    if (VIDEO_MEDIA_EXTENSIONS.has(extension)) {
        return '🎬 Video + Audio';
    }
    return '❓ Unknown';
}

function uniqueByUrl(arr) {
    const seen = new Set();
    return arr.filter(item => {
        const rawUrl = (item && item.url) ? item.url : item;
        const key = normalizeSubtitleUrlForComparison(rawUrl) || rawUrl;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
    });
}

// Collect page-visible media as soon as the content script loads. The network
// listener in background.js complements this with streams the page does not expose.
startAutomaticPageCapture();

function startAutomaticPageCapture() {
    const supportedExtensions = /\.(?:3g2|3gp|aac|ac3|aiff|alac|amr|ape|ass|avi|eac3|f4v|flac|flv|lrc|m2ts|m4a|m4b|m4v|mka|mkv|m3u8|m4s|mov|mp2|mp3|mpd|mp4|mpeg|mpg|mts|oga|ogm|ogg|ogv|opus|smi|srt|ssa|ts|ttml|vtt|wav|webm|wma|wmv)(?:$|[?#])/i;
    const seen = new Set();
    const observedRoots = new WeakSet();
    let scanTimer = 0;

    function normalizeCandidate(value) {
        if (typeof value !== 'string') return '';
        const cleaned = value.replace(/\\\//g, '/').replace(/&amp;/g, '&').replace(/[),.;]+$/, '');
        try {
            const url = new URL(cleaned, window.location.href);
            if (url.protocol !== 'http:' && url.protocol !== 'https:') return '';
            url.username = '';
            url.password = '';
            return url.href;
        } catch {
            return '';
        }
    }

    function isKnownMediaUrl(value) {
        if (!value || isNonMediaWikiPageUrl(value)) return false;
        try {
            const parsed = new URL(value);
            if (supportedExtensions.test(parsed.pathname)) return true;
            for (const [, paramVal] of parsed.searchParams.entries()) {
                if (!paramVal) continue;
                let decoded = paramVal;
                try { decoded = decodeURIComponent(paramVal); } catch {}
                const cleanParam = decoded.split(/[?#]/)[0];
                if (supportedExtensions.test(cleanParam)) return true;
            }
            return false;
        } catch {
            return false;
        }
    }

    function submitUrls(values) {
        const fresh = [];
        for (const value of values) {
            const rawUrl = (value && typeof value === 'object') ? value.url : value;
            const explicitType = (value && typeof value === 'object' && typeof value.type === 'string') ? value.type : '';
            const url = normalizeCandidate(rawUrl);
            if (!url || seen.has(url) || isThumbnailSubtitleUrl(url) || isNonMediaWikiPageUrl(url)) continue;
            seen.add(url);
            fresh.push(explicitType ? { url, type: explicitType } : url);
        }
        for (let offset = 0; offset < fresh.length; offset += 500) {
            chrome.runtime.sendMessage({
                action: 'recordPageMedia',
                items: fresh.slice(offset, offset + 500)
            }, () => void chrome.runtime.lastError);
        }
    }

    const observedTextTrackLists = new WeakSet();
    function observeVideoTextTracks(video) {
        if (!video || !video.textTracks || observedTextTrackLists.has(video.textTracks)) return;
        observedTextTrackLists.add(video.textTracks);
        const onTrackSwitch = () => {
            const runCheck = () => {
                const active = detectActiveSubtitleTrack(lastKnownSubtitlesList, { liveOnly: true });
                if (active && !isSameSubtitleUrl(active, currentDetectedActiveSubtitleUrl)) {
                    setCurrentActiveSubtitleUrl(active);
                } else if (!active && lastKnownSubtitlesList.length > 0) {
                    resolveActiveSubtitleByCueAsync(lastKnownSubtitlesList).catch(() => {});
                }
            };
            runCheck();
            setTimeout(runCheck, 250);
        };
        try {
            video.textTracks.addEventListener('change', onTrackSwitch);
            video.textTracks.addEventListener('addtrack', onTrackSwitch);
        } catch {}
    }

    function maybeCaptureElement(element, found) {
        if (!(element instanceof Element)) return;
        const tagName = element.tagName.toLowerCase();
        if (tagName === 'video' || tagName === 'audio') {
            if (tagName === 'video') observeVideoTextTracks(element);
            if (element.currentSrc && element.currentSrc !== window.location.href) found.push(element.currentSrc);
            const rawSrc = element.getAttribute('src');
            if (rawSrc && rawSrc.trim()) found.push(rawSrc);
        } else if (tagName === 'hlsjs-video') {
            const rawSrc = element.getAttribute('src');
            if (rawSrc && rawSrc.trim()) found.push(rawSrc);
        } else if (tagName === 'source') {
            const rawSrc = element.getAttribute('src');
            if (rawSrc && rawSrc.trim()) found.push(rawSrc);
            if (element.parentElement?.matches('video, audio')) {
                if (element.parentElement.currentSrc && element.parentElement.currentSrc !== window.location.href) {
                    found.push(element.parentElement.currentSrc);
                }
                const parentRaw = element.parentElement.getAttribute('src');
                if (parentRaw && parentRaw.trim()) found.push(parentRaw);
            }
        } else if (tagName === 'track') {
            const rawSrc = element.getAttribute('src');
            let trackUrl = '';
            if (rawSrc && rawSrc.trim()) {
                trackUrl = rawSrc.trim();
            } else {
                const trackId = element.getAttribute('id') || '';
                if (/^own:https?:\/\//i.test(trackId)) trackUrl = trackId.slice(4).trim();
            }
            if (trackUrl && !isThumbnailSubtitleUrl(trackUrl)) {
                const langLabel = detectSubtitleLanguage(trackUrl, element, null);
                const subType = (langLabel && langLabel !== '📄 Unknown Language') ? langLabel : 'subtitle';
                found.push({ url: trackUrl, type: subType });
            }
        } else if (tagName === 'a') {
            const raw = element.getAttribute('href');
            if (raw) {
                const candidate = normalizeCandidate(element.href || raw);
                if (candidate && isKnownMediaUrl(candidate)) found.push(candidate);
            }
        }
    }

    function scanNode(node, found) {
        if (!node) return;
        collectInlineScriptUrls(node, found);
        if (node instanceof Element) {
            maybeCaptureElement(node, found);
            if (node.shadowRoot) observeRoot(node.shadowRoot, found);
        }
        if (node.querySelectorAll) {
            for (const element of node.querySelectorAll('video, audio, hlsjs-video, source, track, a[href]')) {
                maybeCaptureElement(element, found);
            }
            for (const element of node.querySelectorAll('*')) {
                if (element.shadowRoot) observeRoot(element.shadowRoot, found);
            }
        }
    }

    function collectInlineScriptUrls(root, found) {
        const scripts = [];
        if (root instanceof HTMLScriptElement && !root.src) scripts.push(root);
        if (root.querySelectorAll) scripts.push(...root.querySelectorAll('script:not([src])'));
        if (!scripts.length) return;
        const pattern = /https?:\\?\/\\?\/[^\s"'<>\\]+?\.(?:3g2|3gp|aac|ac3|aiff|alac|amr|ape|ass|avi|eac3|f4v|flac|flv|lrc|m2ts|m4a|m4b|m4v|mka|mkv|m3u8|m4s|mov|mp2|mp3|mpd|mp4|mpeg|mpg|mts|oga|ogm|ogg|ogv|opus|smi|srt|ssa|ts|ttml|vtt|wav|webm|wma|wmv)(?:\?[^\s"'<>\\]*)?/gi;
        let scanned = 0;
        for (const script of scripts) {
            const source = script.textContent || '';
            scanned += source.length;
            const matches = (source.match(pattern) || []).slice(0, 30);
            for (const match of matches) {
                const candidate = normalizeCandidate(match);
                if (candidate && isKnownMediaUrl(candidate)) found.push(candidate);
            }
            if (scanned >= 2000000 || found.length >= 500) break;
        }
    }

    function observeRoot(root, initialFound = []) {
        if (!root || observedRoots.has(root)) return;
        observedRoots.add(root);
        scanNode(root, initialFound);
        const observer = new MutationObserver((mutations) => {
            const addedUrls = [];
            for (const mutation of mutations) {
                if (mutation.type === 'attributes') {
                    maybeCaptureElement(mutation.target, addedUrls);
                }
                for (const addedNode of mutation.addedNodes) scanNode(addedNode, addedUrls);
            }
            submitUrls(addedUrls);
        });
        observer.observe(root, {
            subtree: true,
            childList: true,
            attributes: true,
            attributeFilter: ['src', 'href']
        });
    }

    function collectPerformanceResources() {
        const found = [];
        for (const entry of performance.getEntriesByType('resource')) {
            if (isKnownMediaUrl(entry.name)) found.push(entry.name);
        }
        submitUrls(found);
    }

    function scheduleScan(target = document) {
        clearTimeout(scanTimer);
        scanTimer = setTimeout(() => {
            const found = [];
            scanNode(target, found);
            submitUrls(found);
            collectPerformanceResources();
        }, 250);
    }

    const initialFound = [];
    observeRoot(document, initialFound);
    submitUrls(initialFound);
    collectPerformanceResources();

    document.addEventListener('play', (event) => scheduleScan(event.target), true);
    document.addEventListener('loadedmetadata', (event) => scheduleScan(event.target), true);
    document.addEventListener('durationchange', (event) => scheduleScan(event.target), true);

    let lastTimeupdateSubtitleCheckAt = 0;
    document.addEventListener('timeupdate', (event) => {
        if (event.target && event.target.tagName === 'VIDEO') {
            observeVideoTextTracks(event.target);
            const now = Date.now();
            if (now - lastTimeupdateSubtitleCheckAt < 1500) return;
            lastTimeupdateSubtitleCheckAt = now;
            const active = detectActiveSubtitleTrack(lastKnownSubtitlesList, { liveOnly: true });
            if (active && !isSameSubtitleUrl(active, currentDetectedActiveSubtitleUrl)) {
                setCurrentActiveSubtitleUrl(active);
            }
        }
    }, true);

    document.addEventListener('click', () => {
        setTimeout(() => {
            const active = detectActiveSubtitleTrack(lastKnownSubtitlesList, { liveOnly: true });
            if (active && !isSameSubtitleUrl(active, currentDetectedActiveSubtitleUrl)) {
                setCurrentActiveSubtitleUrl(active);
            } else if (!active && lastKnownSubtitlesList.length > 0) {
                resolveActiveSubtitleByCueAsync(lastKnownSubtitlesList).catch(() => {});
            }
        }, 500);
    }, true);

    try {
        let initialBufferedBatchSeen = false;
        const resourceObserver = new PerformanceObserver((list) => {
            const found = [];
            const candidateActiveSubtitles = [];
            for (const entry of list.getEntries()) {
                if (isKnownMediaUrl(entry.name)) {
                    found.push(entry.name);
                    const ext = getMediaExtension(entry.name);
                    if (SUBTITLE_MEDIA_EXTENSIONS.has(ext) && !isThumbnailSubtitleUrl(entry.name)) {
                        if (!isInternalProbedSubtitleUrl(entry.name)) {
                            candidateActiveSubtitles.push(entry.name);
                        }
                    }
                }
            }
            if (candidateActiveSubtitles.length === 1 && (initialBufferedBatchSeen || !currentDetectedActiveSubtitleUrl)) {
                setCurrentActiveSubtitleUrl(candidateActiveSubtitles[0]);
            }
            initialBufferedBatchSeen = true;
            submitUrls(found);
        });
        resourceObserver.observe({ type: 'resource', buffered: true });
    } catch {
        // Resource timing support varies across browsers and restricted pages.
    }
}

globalThis.extractMediaLinks = extractMediaLinks;
globalThis.detectActiveSubtitleTrack = detectActiveSubtitleTrack;
globalThis.getActiveSubtitleUrl = () => currentDetectedActiveSubtitleUrl || globalThis.bmeActiveSubtitleUrl || '';
globalThis.setCurrentActiveSubtitleUrl = setCurrentActiveSubtitleUrl;
globalThis.cacheSubtitleText = cacheSubtitleText;
globalThis.setKnownSubtitlesList = setKnownSubtitlesList;
globalThis.resolveActiveSubtitleByCueAsync = resolveActiveSubtitleByCueAsync;
globalThis.markInternalProbedSubtitleUrl = markInternalProbedSubtitleUrl;
globalThis.isInternalProbedSubtitleUrl = isInternalProbedSubtitleUrl;
}

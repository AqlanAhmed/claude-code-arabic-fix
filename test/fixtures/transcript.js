// Content patterns taken from a real, long Arabic working session in Claude
// Code (about 900 messages: reviews, price quotes, step-by-step guides,
// WhatsApp pastes). Each fixture keeps the exact shape of what was written —
// markdown structure, where the English sits, punctuation, numbers — with
// names, amounts, links and identifiers replaced by neutral ones.
//
// `order` lists runs in logical (typing) order; the test checks they appear
// in that order on screen for the given direction. `side` is where the block
// containing the first run must be aligned.

module.exports = [
  // --- assistant answers --------------------------------------------------
  {
    name: "paragraph opening with a bold English name",
    kind: "assistant",
    source: "**Claude Code** يدعم العربي في المحادثة الآن.",
    order: ["Claude", "يدعم", "الآن"],
    dir: "rtl",
    side: "right",
  },
  {
    name: "bullet opening with a bold code label, English in parentheses",
    kind: "assistant",
    source:
      "- **R2:** يصير طابوراً (outbox) بدل 100 رسالة داخل أمر واحد.\n- **R3:** منع التكرار يُبنى على مفتاح فريد.",
    order: ["R2", "يصير", "(", "outbox", "100"],
    dir: "rtl",
    side: "right",
    markers: "right",
  },
  {
    name: "verdict with guillemets and an English tag in parentheses",
    kind: "assistant",
    source: "**الحكم: «موافقة بعد إصلاحات» (APPROVE-WITH-FIXES).** بنية المركز سليمة.",
    order: ["الحكم", "موافقة", "APPROVE", "بنية"],
    dir: "rtl",
    side: "right",
  },
  {
    name: "prices, thousands separators and a percentage",
    kind: "assistant",
    source: "السعر قبل الخصم 12,300، والخصم 10% (1,230)، والصافي **11,070 ريال**.",
    order: ["السعر", "12,300", "10%", "1,230", "11,070", "ريال"],
    dir: "rtl",
    side: "right",
    ltrRuns: [["12", ",300"]],
  },
  {
    name: "an ISO date at the end of a bullet",
    kind: "assistant",
    source: "- العرض صالح حتى 2027-03-14.",
    // The date itself is painted "14-03-2027" here: after Arabic letters the
    // Unicode bidi algorithm turns its digits into Arabic numbers and the
    // hyphens into neutrals. Only inserting marks into the text could change
    // that (see README, known limitations); the sentence around it is checked.
    order: ["العرض", "حتى", "2027"],
    dir: "rtl",
    side: "right",
    markers: "right",
  },
  {
    name: "a Windows path in backticks",
    kind: "assistant",
    source: "المسار الكامل: `C:\\Users\\Example\\projects\\demo\\offer-2026-01-15.pdf`",
    order: ["المسار", "C:"],
    dir: "rtl",
    side: "right",
    ltrRuns: [["C:", "offer"]],
  },
  {
    name: "a markdown link to a local file",
    kind: "assistant",
    source: "العرض جاهز للإرسال: [offer-2026-01-15.pdf](offer-2026-01-15.pdf)",
    order: ["العرض", "للإرسال", "offer"],
    dir: "rtl",
    side: "right",
  },
  {
    name: "guillemets around a title with an English brand",
    kind: "assistant",
    source: "إذا تبي الكلمة صريحة أكثر، أغيّر العنوان إلى «واتساب متكامل داخل المنصة (Meta)».",
    order: ["إذا", "واتساب", "Meta"],
    dir: "rtl",
    side: "right",
  },
  {
    name: "an IBAN after an Arabic label",
    kind: "assistant",
    source: "الآيبان: SA00 1234 5678 9012 3456 7890",
    order: ["الآيبان", "SA00"],
    dir: "rtl",
    side: "right",
    ltrRuns: [["SA00", "1234"], ["1234", "7890"]],
  },
  {
    name: "a heading with an English brand and a parenthesis",
    kind: "assistant",
    source: "## تجربة Zoom الحقيقية: خطواتك (حوالي 10 دقائق)",
    order: ["تجربة", "Zoom", "خطواتك", "حوالي"],
    dir: "rtl",
    side: "right",
  },
  {
    name: "numbered steps with nested bullets",
    kind: "assistant",
    source:
      "1. **سجّل حساب Zoom مجاني** على `zoom.us` بإيميلك الشخصي.\n   - افتح الموقع واضغط زر التسجيل\n   - اختر **General App** من القائمة\n2. **أنشئ التطبيق** من لوحة المطور",
    order: ["سجّل", "Zoom", "zoom.us", "بإيميلك"],
    dir: "rtl",
    side: "right",
    markers: "right",
    nestedMarkers: "right",
  },
  {
    name: "English review findings nested under an Arabic item",
    kind: "assistant",
    source:
      "- **F1:** الثغرة الأولى في رمز التحقق\n  - Where: `modules/ai/service.ts:233` together with `otpRequest`.\n  - Defect: any request from an unverified user calls `otpRequest` again.",
    order: ["F1", "الثغرة", "التحقق"],
    dir: "rtl",
    side: "right",
    markers: "right",
    nestedMarkers: "left",
  },
  {
    name: "a step whose bullet starts with an English label",
    kind: "assistant",
    source:
      "1. **اضغط زر ➕ الأزرق** بجانب كلمة **Developer** أعلى اليسار.\n2. **اختر General App** من القائمة. إذا سألك عن طريقة الإدارة، اختر **User-managed**.",
    order: ["اضغط", "➕", "Developer", "اليسار"],
    dir: "rtl",
    side: "right",
    markers: "right",
  },
  {
    name: "a loose list (blank line between items)",
    kind: "assistant",
    source: "- البند الأول في القائمة\n\n- البند الثاني بعد سطر فارغ",
    order: ["البند", "الأول"],
    dir: "rtl",
    side: "right",
    markers: "right",
  },
  {
    name: "a code block inside an Arabic numbered list",
    kind: "assistant",
    source: "1. شغّل الأمر التالي في الطرفية:\n\n   ```bash\n   npm test -- --watch\n   ```\n\n2. راجع النتيجة",
    order: ["شغّل", "الطرفية"],
    dir: "rtl",
    side: "right",
    markers: "right",
    code: "npm test",
  },
  {
    name: "a quoted message that holds a numbered list",
    kind: "assistant",
    source:
      "> هلا، صار عندنا قاعة حقيقية داخل المنصة:\n>\n> 1. افتح الرابط وادخل بالرمز اللي يوصل إيميلك.\n> 2. سجّل دخول بدور المدرب: اسم الدخول `trainer`.",
    order: ["هلا", "صار", "المنصة"],
    dir: "rtl",
    side: "right",
    markers: "right",
    quote: "right",
  },
  {
    name: "a findings table whose first column is a bold code",
    kind: "assistant",
    source:
      "| | الثغرة | مثال يبيّن الخطر |\n|---|---|---|\n| **F1** | حد محاولات رمز التحقق | يكتب رمزاً خطأ مرتين، ثم «كم باقي علي؟» |\n| **F4** | الغياب بنسبة 20% بالضبط | خطأ تقريب: `1-4/5` يعطي `0.1999…` |",
    table: { first: "F1", second: "حد محاولات" },
    order: ["الغياب", "20%", "بالضبط"],
    dir: "rtl",
  },
  {
    name: "a table cell opening with an emoji verdict",
    kind: "assistant",
    source: "| الأداة | الحكم |\n|---|---|\n| **archify** | ✅ **يستاهل.** يحول فكرة أو كوداً إلى مخطط تفاعلي. |",
    table: { first: "archify", second: "يستاهل" },
    order: ["✅", "يستاهل", "يحول"],
    dir: "rtl",
  },
  {
    name: "a task list",
    kind: "assistant",
    source: "- [x] تم رفع النسخة الجديدة\n- [ ] نشر الإضافة في المتجر",
    order: ["تم", "رفع", "النسخة"],
    dir: "rtl",
    side: "right",
    markers: "right",
    checkbox: "right",
  },
  {
    name: "an English sentence that opens with an Arabic quote",
    kind: "assistant",
    source: "«تمام» is what the client replied, so we ship the build today.",
    order: ["is what", "client", "today"],
    dir: "ltr",
    side: "left",
  },

  // --- user messages --------------------------------------------------------
  {
    name: "user message opening with an English product name",
    kind: "user",
    source: "PostHog مستقبلية نقترحها لهم ممكن",
    order: ["PostHog", "مستقبلية", "ممكن"],
    dir: "rtl",
    bubble: "right",
  },
  {
    name: "user message opening with an English phrase",
    kind: "user",
    source: "code execution مع MCP  وهذي ايوه نعملها لهم كذا بعدين",
    order: ["code", "مع", "MCP", "وهذي"],
    dir: "rtl",
    bubble: "right",
  },
  {
    name: "short Arabic reply",
    kind: "user",
    source: "تمام",
    order: ["تمام"],
    dir: "rtl",
    bubble: "right",
  },
  {
    name: "emoji-only reply",
    kind: "user",
    source: "👍",
    bubble: "left",
  },
  {
    name: "pasted WhatsApp lines with timestamps",
    kind: "user",
    source: "[12:31 PM, 10/28/2026] فلان: ضيف ملاحظة\n[12:32 PM, 10/28/2026] فلان: ولا راح يكون سحابي؟",
    order: ["PM", "فلان", "ملاحظة"],
    dir: "rtl",
    bubble: "right",
  },
  {
    name: "Arabic request followed by a pasted link",
    kind: "user",
    source: "نبغا نعملها للـMCP توفر لنا توكنز كثير\nhttps://github.com/example/archify.git",
    order: ["نبغا", "MCP", "توفر"],
    dir: "rtl",
    bubble: "right",
    ltrRuns: [["https", "archify"]],
  },
  {
    name: "English user message",
    kind: "user",
    source: "push the branch and open the PR please",
    order: ["push", "branch", "please"],
    dir: "ltr",
    bubble: "left",
  },
];

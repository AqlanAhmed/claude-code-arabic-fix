# Claude Code Arabic Fix: قواعد التشغيل

> تعليمات كل الوكلاء لهذا المستودع. القواعد العامة في `C:\Users\Ahmed\AGENTS.md`، وطلب أحمد الصريح يغلب الكل.

## نظرة عامة
إضافة VS Code تصلّح اتجاه العربي (RTL) داخل نافذة Claude Code. المستودع **عام**. الإضافة في `extension/` (JavaScript بلا بناء)، والاختبارات (`node --test`) في `test/` مع jsdom وpuppeteer-core، وتشتغل على Windows بـChrome حقيقي.

## الأوامر
| الغرض | الأمر |
|---|---|
| الاختبارات كلها | `npm test` (الاختبارات بالمتصفح تحتاج Chrome ومسار `CHROME_PATH`) |
| تثبيت الاعتماديات من القفل | `npm ci` |

## النشر
- `publish.yml` يعمل عند نشر release فقط (`release: published`)، ويرفع إلى VS Code Marketplace بـOIDC (Trusted Publishing) من بيئة `marketplace` التي تحتاج اعتماد أحمد. الدمج في `main` لا ينشر شيئاً.
- `@vscode/vsce` مثبّت بالإصدار نفسه في مكانين: `npx @vscode/vsce@4.1.1` في `publish.yml`، و`devDependencies` في `package.json` (مع القفل). الثاني هناك ليفحصه الفحص الأمني ويحدّثه Dependabot، **فعند رفع أحدهما غيّر الآخر في الـPR نفسه**.

## الفحص الأمني وDependabot (2026-12-01)
- **الفحص الليلي:** `.github/workflows/security-scan.yml` (01:57 بتوقيت الرياض + `workflow_dispatch`): OSV-Scanner و`npm audit`. مستقل لا يعمل على push ولا PR ولا يمس `publish.yml`. jobان: `scan` (`contents: read`) و`issues` (`issues: write`، لا يثبّت شيئاً). والبلاغات تُلمس على الفرع الافتراضي فقط.
  - **المخرجات:** artifact `security-scan` (المخطط في araa-panel `docs/security-scan-schema.md`)، وبلاغ واحد لكل ثغرة وحزمة بوسمي `security` و`severity:<level>`. **قبول الخطر:** إغلاق البلاغ بسبب «غير مخطط» أو الوسم `risk-accepted` يمنع إعادة فتحه.
  - **المستودع عام: البلاغات تظهر للعموم.** تبليغ الثغرات في الإضافة نفسها خاص عبر تبويب Security (`SECURITY.md`).
  - السكربت في `.github/scripts/` نفسه في كل مستودعاتنا، فعدّله فيها معاً. OSV-Scanner مثبّت بالإصدار وSHA-256، وتحديثه يدوي بإصدار عمره 14 يوماً على الأقل.
- **⚠️ GitHub يعطّل الـworkflows المجدولة تلقائياً بعد 60 يوماً بلا نشاط في مستودع عام.** هذا المستودع قليل النشاط، فإن توقف الفحص الليلي بصمت فشغّله من تبويب Actions (Enable workflow)، أو ادفع commit. تحقق منه كل شهرين على الأقل (`gh workflow list -R AqlanAhmed/claude-code-arabic-fix --all`).
- **Dependabot هو البوت الوحيد** (`.github/dependabot.yml`): npm (أدوات الاختبار والنشر فقط، لا شيء منها داخل الـ.vsix) وgithub-actions، أسبوعياً بـ`cooldown` 14 يوماً وتجميع patch وminor.
- **الدمج يدوي دائماً:** لا CI على الـPR هنا (الاختبارات تعمل عند الإصدار فقط)، ولا branch protection، فلا شيء يُلزم الدمج بفحص أخضر. شغّل `npm test` محلياً قبل دمج أي PR يمس الاعتماديات. وإصلاحات الثغرات تتجاوز مهلة 14 يوماً فتحتاج موافقة أحمد.

## ما يحتاج كلمة أحمد
- إصدار release جديد (ينشر للـMarketplace)، وأي تغيير في `publish.yml` أو بيئة `marketplace`.

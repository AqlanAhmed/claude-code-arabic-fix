# Claude Code Arabic Fix (VS Code) — إصلاح العربي لإضافة Claude Code

**English:** Fixes Arabic/RTL text rendering inside the Claude Code extension chat panel in Visual Studio Code — automatic RTL direction, right alignment, proper list markers, and auto-direction while typing, while keeping code blocks LTR. Works on Windows, macOS, and Linux. Inspired by the [Claude Arabic Fix](https://chromewebstore.google.com/detail/claude-arabic-fix/fbigmifidpomomfafkacnefbaingljok) Chrome extension for Claude.ai.

---

يصلّح اتجاه النص العربي (RTL) والمحاذاة والقوائم داخل نافذة محادثة Claude Code في Visual Studio Code — نفس فكرة إضافة "Claude Arabic Fix" لمتصفح كروم.

## ⭐ أسهل طريقة: التركيب كإضافة VS Code (موصى بها)

**English:** Download `claude-code-arabic-fix-x.x.x.vsix` from the [latest release](https://github.com/Ahmed-EraGroup/claude-code-arabic-fix/releases/latest), then in VS Code: Extensions panel → `···` menu → **Install from VSIX**. The fix applies itself automatically — even after Claude Code updates.

1. حمّل ملف `claude-code-arabic-fix-x.x.x.vsix` من [أحدث إصدار](https://github.com/Ahmed-EraGroup/claude-code-arabic-fix/releases/latest)
2. في VS Code: افتح تبويب الإضافات (Extensions) → اضغط قائمة `···` أعلى التبويب → **Install from VSIX** → اختر الملف
3. أعد تحميل النافذة لما تطلب منك — انتهينا ✅

الإضافة **تعيد تطبيق الإصلاح تلقائيًا بعد كل تحديث لـ Claude Code** — ما تحتاج تسوي أي شيء يدوي بعدها. مصدر الإضافة في مجلد [`extension/`](extension/).

أو من سطر الأوامر:
```
code --install-extension claude-code-arabic-fix-1.3.0.vsix
```

### الإعدادات (نسخة الإضافة)

من `File → Preferences → Settings` وابحث عن `Claude Arabic Fix`:

| الإعداد | الافتراضي | الوصف |
| --- | --- | --- |
| `claudeArabicFix.enabled` | `true` | تفعيل الإصلاح أو إزالته بالكامل |
| `claudeArabicFix.fontFamily` | خط المحرر | الخط العربي، مثال: `Cairo, 'Noto Naskh Arabic', Tahoma` |
| `claudeArabicFix.lineHeight` | `1.7` | ارتفاع السطر للنص العربي |
| `claudeArabicFix.forceRtlLayout` | `false` | قلب تخطيط لوحة المحادثة كاملًا إلى RTL |
| `claudeArabicFix.showReloadPrompt` | `true` | إظهار إشعار إعادة تحميل النافذة |
| `claudeArabicFix.showStatusBarItem` | `true` | مؤشر شريط الحالة (اضغط عليه لشاشة التشخيص) |

مؤشر شريط الحالة يبيّن هل الإصلاح مطبّق على إصدار Claude Code الشغّال حاليًا، وبالضغط عليه تفتح شاشة `Status / Diagnostics`.

---

## الطريقة اليدوية (سكربتات)

### المتطلبات
- VS Code مثبت فيه إضافة **Claude Code** (من Anthropic)
- يدعم Windows و macOS و Linux

## طريقة التركيب — Windows

1. فك الضغط عن المجلد في أي مكان (مثلاً سطح المكتب)
2. افتح المجلد، واضغط بزر الفأرة الأيمن على ملف `install.ps1` واختر **Run with PowerShell**

   أو افتح PowerShell داخل المجلد ونفّذ:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
3. إذا ظهرت رسالة `Done. Reload VS Code...` فالتركيب نجح
4. أغلق VS Code وافتحه من جديد — انتهينا ✅

## طريقة التركيب — macOS / Linux

1. فك الضغط عن المجلد في أي مكان
2. افتح تطبيق **Terminal** واسحب المجلد داخله بعد كتابة `cd ` (مسافة بعدها)، ثم اضغط Enter
3. نفّذ الأمرين:
   ```bash
   chmod +x install.sh
   ./install.sh
   ```
4. إذا ظهرت رسالة `Done...` فالتركيب نجح
5. أغلق VS Code تمامًا (`Cmd+Q` في الماك) وافتحه من جديد — انتهينا ✅

## ملاحظات مهمة

- **بعد كل تحديث لإضافة Claude Code** ينمسح الإصلاح (لأن التحديث يستبدل ملفات الإضافة). الحل: أعد تشغيل السكربت مرة ثانية وأعد فتح VS Code.
- السكربت يأخذ نسخة احتياطية (`.bak`) من الملفات الأصلية قبل التعديل.
- **لإزالة الإصلاح** نهائيًا:
  - Windows: `powershell -ExecutionPolicy Bypass -File .\install.ps1 -Remove`
  - macOS / Linux: `./install.sh --remove`

## وش يسوي بالضبط؟

يضيف كود صغير (JS + CSS) داخل واجهة المحادثة:
- يكتشف النص العربي تلقائيًا ويحوّله RTL مع محاذاة يمين
- القوائم المرقمة والنقطية تصير علاماتها على اليمين
- حقل الكتابة يكتشف الاتجاه تلقائيًا وأنت تكتب
- الأكواد البرمجية تبقى دائمًا LTR حتى داخل النص العربي

## التطوير والاختبارات

```
npm install
npm test
```

يشغّل 109 اختبارًا: سلوك الإضافة نفسها (ترقيع، إعدادات، إزالة، تعدد إصدارات Claude Code، حالات الفشل) عبر مجلد إضافات وهمي و`vscode` مُحاكى، تشغيل الكود المحقون داخل DOM حقيقي (jsdom) للتحقق من قرارات الاتجاه، و**62 اختبارًا في متصفح Chrome فعلي** (منها 27 مخصّصة لخلط العربي بالإنجليزي) (`npm run test:browser`) تقيس أين وقع النص والصناديق فعلًا: محاذاة الفقرات، ترتيب الجمل المجزّأة، موضع الجداول وأعمدتها، بقاء الأكواد LTR، فقاعات المستخدم، شريط الكتابة، والبث التدريجي.

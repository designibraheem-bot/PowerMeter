<div dir="rtl">

# ⚡ عداد كهرباء الجهاز — Power Meter

عداد بيحسب **قديش لابتوبك بيسحب كهرباء** من الحيط، بالواط وبالكيلوواط ساعة، وبيحوّلها لتكلفة حسب سعر الكهربا عندك.
بيشتغل على جهازك بس: بدون إنترنت، بدون حساب، وبدون اشتراك.

صمّمه **إبراهيم** 💜💛 — تابعني على انستقرام **[‎@ibraheem__designer‎](https://www.instagram.com/ibraheem__designer/)** عشان يوصلك كل أداة جديدة.

[![Instagram](https://img.shields.io/badge/Instagram-@ibraheem__designer-3f256c?style=for-the-badge&logo=instagram&logoColor=ebb129)](https://www.instagram.com/ibraheem__designer/)

![الواجهة](docs/screenshot-live.jpg)

## ✨ شو بيعمل

- **قياس حي كل ثانيتين**: عدّاد دائري للواط (0–300 W) مقسوم حسب القطع: المعالج، كرت الشاشة، الشاشة والقطع، وشحن البطارية.
- **بيحسب بس والجهاز على الشاحن**: لما تشيل الشاحن بيوقف العدّ لحاله، لأنه ما في سحب من كهربا البيت. الطاقة اللي بتصرفها من البطارية بتنحسب لما ترجع تشحنها، فما في شي بيضيع وما في شي بينحسب مرتين.
- **شريط الكيلو**: بيوريك قديش ضايل لتوصل 1 كيلوواط ساعة، وبينبّهك لما تقرّب ولما توصل.
- **الساعة واليوم والشهر** مع التكلفة، **وتوقّع فاتورة الشهر**، ومقارنة اليوم بأمس.
- **مين استهلك؟** ترتيب البرامج حسب استهلاكها (تقديري).
- **جلسات مشاريع**: ابدأ جلسة (مثلاً «مونتاج فيديو») وبتعرف قديش كلّفتك.
- **ميزانية يومية وشهرية** وتنبيه لو السحب عالي.
- **كرت «دقة القياس»** بيوريك أي جزء من الرقم مقاس مباشرة وأي جزء تقدير.
- **صحة البطارية**، تقرير شهري للطباعة، وتصدير لإكسل.
- **بيشتغل لحاله** مع تشغيل ويندوز، **وبيرجع لحاله** إذا وقف لأي سبب.
- أيقونة جنب الساعة بتعرض الواط الحالي.

## 📋 المتطلبات

| | |
|---|---|
| النظام | ويندوز 10 أو 11 (64-bit) |
| بايثون | **Python 3.10 أو أحدث** من [python.org](https://www.python.org/downloads/). وقت التثبيت علّم ✅ **Add python.exe to PATH** |
| اختياري | كرت NVIDIA (بيتقاس سحبه بدقة) |

ما بيحتاج Claude ولا أي برنامج تاني ولا إنترنت.

## 🚀 التثبيت (5 دقائق)

1. ثبّت بايثون (شوف المتطلبات فوق) وما تنسى **Add to PATH**.
2. نزّل **`PowerMeter.zip`** من صفحة [Releases](../../releases/latest).
3. كليك يمين على الملف ← **Extract All** (فك الضغط) وحطه بمكان ثابت، مثلاً `Documents`.
4. ادخل المجلد ودبل كليك على **`INSTALL.bat`**.
5. اكتب **سعر الكيلوواط ساعة** من فاتورتك، واكتب **العملة**.
6. لما يسألك إذا بدك يشتغل مع ويندوز اضغط **Enter** (يعني نعم).

خلص! بتنفتح الصفحة لحالها، وبيظهر رقم الواط جنب الساعة تحت (إذا ما شفته اضغط السهم الصغير **˄**).

> إذا ويندوز طلّع رسالة «Windows protected your PC» اضغط **More info** ← **Run anyway**. الملفات نصوص مفتوحة وبتقدر تقرأها كلها.

الشرح الكامل خطوة بخطوة بملف **`START-HERE.html`** جوّا المجلد.

## 🖱️ الاستخدام

| بدك… | اعمل |
|---|---|
| تفتح الصفحة | دبل كليك على الرقم جنب الساعة، أو أيقونة **Power Meter Dashboard** على سطح المكتب |
| تشغّله | أيقونة **Power Meter** على سطح المكتب |
| توقفه | كليك يمين على الرقم جنب الساعة ← «إيقاف العداد»، أو `STOP.bat` |
| تغيّر السعر أو العملة أو الميزانية | تبويب **⚙️ الإعدادات والجهاز** بالصفحة ← احفظ |
| يشتغل أو ما يشتغل مع ويندوز | `tools\startup-on.bat` أو `tools\startup-off.bat` |

![المساعدة](docs/screenshot-help.jpg)

## 🎯 كيف بيحسب، وقديش دقيق؟

العداد بيتبع الكهربا من الحيط لكل قطعة:

| الجزء | المصدر |
|---|---|
| المعالج | ✅ **مقاس** من عدّاد الطاقة اللي جوّا المعالج (Windows Energy Meter / RAPL)، ومعه فقد منظّم الجهد |
| كرت الشاشة | ✅ **مقاس** من NVIDIA. ولما يكون نايم بيتحسب صفر، والعداد ما بيصحّيه |
| شحن البطارية | ✅ **مقاس** من البطارية |
| الشاشة وباقي القطع | 🧠 **بيتعلّمها العداد** من قياس البطارية الحقيقي، مع أثر سطوع الشاشة |
| فقد الشاحن | 📐 **نموذج**: الشاحن بيضيّع أكثر بالأحمال الخفيفة |

- الأرقام **قياس من داخل الجهاز**، مش من عدّاد البيت.
- لأعلى دقة: اشتغل على البطارية 5 دقائق مرة وحدة عشان يتعلّم، أو استخدم **المعايرة بقابس ذكي** فيه عدّاد واط (من تبويب الإعدادات).
- **انفحص على:** لابتوب إنتل مع كرت NVIDIA. على أجهزة AMD أو بدون عدّاد طاقة للمعالج، المعالج بيتقدّر من نسبة الاستخدام، وبتطلع «تقدير تقريبي» فوق.

## 🔒 الخصوصية

- كل البيانات بمجلد `data` جوّا مجلد البرنامج، على جهازك بس.
- الصفحة ما بتنفتح إلا من نفس الجهاز (`127.0.0.1`).
- بيسجّل **أسماء** البرامج بس (مثل `chrome`)، وما بيقرأ شو فاتح فيها.
- ما بيبعت شي لأي مكان. الاستثناء الوحيد: ملخّص تيليجرام إذا إنت فعّلته بنفسك من `config.json`.

## 🗑️ إلغاء التثبيت

شغّل `tools\startup-off.bat` وبعده `STOP.bat`، احذف أيقونتي سطح المكتب، واحذف المجلد. ما بيضل أي شي على الجهاز.

## 🛠️ حل المشاكل

| المشكلة | الحل |
|---|---|
| `Python not found` | ثبّت بايثون وعلّم **Add to PATH**، أو أعد تشغيل الجهاز بعد التثبيت |
| مكتوب «على البطارية — العداد واقف» | طبيعي، الشاحن مش موصول. وصّله وبيرجع يعدّ لحاله |
| الصفحة ما بتفتح | شغّل `run.bat` عشان تشوف رسالة الخطأ، أو افتح `data\meter.log` |
| المنفذ مشغول | غيّر `port` بملف `config.json` |

## 👩‍💻 للمطوّرين

```
app/            العداد (Python بدون مكتبات خارجية) + sampler.ps1 (القراءات) + tray.ps1 (الأيقونة والمراقب)
app/web/        الصفحة (HTML/CSS/JS بدون مكتبات)
tools/          سكربتات التثبيت والتشغيل مع ويندوز
tests/          الاختبارات
```

تشغيل الاختبارات (بتستخدم مجلد مؤقت وما بتلمس بياناتك):

```
python tests/test_all.py
```

## 💜 تابعني

إذا عجبك البرنامج، تابعني على انستقرام **[‎@ibraheem__designer‎](https://www.instagram.com/ibraheem__designer/)**: أدوات وتصاميم جديدة، وهناك بتقدر تبعتلي اقتراحاتك ومشاكلك.

## 📄 الرخصة

[MIT](LICENSE): حر للاستخدام والتعديل والمشاركة.

</div>

---

## English summary

**Power Meter** measures how much electricity a Windows laptop draws from the wall, in W and kWh, and turns it into cost at your tariff. It runs locally with no cloud, account or telemetry.

- Live reading every 2 s: CPU via Windows Energy Meter (RAPL), NVIDIA GPU via `nvidia-smi` (without waking a sleeping GPU), battery charge rate, and a learned screen/other estimate that accounts for brightness. A load-dependent charger-efficiency model gives the wall draw.
- Counts **only while plugged in**. Energy used on battery is counted later as charging energy, so nothing is double-counted.
- Per-app attribution, sessions, budgets, a monthly bill forecast, battery health, CSV export and a printable report.
- Auto-starts with Windows and restarts itself if it stops. Tray icon shows live watts.
- **Requirements:** Windows 10/11 and Python 3.10+ (added to PATH). No third-party packages.
- **Install:** download `PowerMeter.zip` from Releases, extract it and run `INSTALL.bat`.
- Made by Ibraheem. Follow on Instagram: [@ibraheem__designer](https://www.instagram.com/ibraheem__designer/)
- UI is in Arabic. Tested on Intel + NVIDIA laptops; on AMD CPUs it falls back to a utilisation-based estimate.

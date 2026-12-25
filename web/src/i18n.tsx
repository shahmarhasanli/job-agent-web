import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

const en = {
  brand: "Job agent",
  language: "Language",
  loading: "Loading",
  cancel: "Cancel",

  welcome_title: "Your CV in.\nThe right jobs out.",
  welcome_text: "See which tech jobs fit you and why, then get a CV and cover letter written for each one.",
  welcome_1: "No forms to study. A few simple questions.",
  welcome_2: "Nothing is ever sent to an employer for you.",
  welcome_3: "Download or delete all your data at any time.",
  signin_title: "Start or sign in",
  signin_text: "We'll email you a code. There is no password to remember.",
  signin_google: "Continue with Google",
  signin_or: "or",
  signin_email: "Your email",
  signin_send: "Email me a code",
  signin_sending: "Sending",
  signin_code_title: "Check your email",
  signin_code_text: "We sent a 6-digit code to {email}. It works for 10 minutes.",
  signin_code: "Code",
  signin_open: "Continue",
  signin_checking: "Checking",
  signin_again: "Send a new code",
  signin_sent_again: "We sent a new code. The old one no longer works.",
  signin_change: "Use another email",

  nav_home: "Home",
  nav_account: "Account",
  home_title: "You're in",
  home_text: "Your account is ready. The next step, adding your CV, isn't open yet.",

  account_title: "Account",
  account_email: "Signed in as",
  account_language_saved: "Language saved",
  account_data_title: "Your data",
  account_data_text: "Everything we keep about you, in one file.",
  account_download: "Download my data",
  account_signout: "Sign out",
  account_delete_title: "Delete account",
  account_delete_text: "This deletes your account and everything in it. It can't be undone.",
  account_delete: "Delete my account",
  account_delete_ask: "Delete everything?",
  account_delete_yes: "Yes, delete everything",
  account_deleting: "Deleting",
  account_deleted: "Your account and all its data are deleted.",

  notfound_title: "This page doesn't exist",
  notfound_text: "The link may be old or mistyped.",
  notfound_home: "Go to the home page",

  error_wrong_code: "That code isn't right, or it's too old. Check it, or send a new one.",
  error_too_many_tries: "Too many tries. Please wait up to an hour and try again.",
  error_email_failed: "The email couldn't be sent. Please try again in a few minutes.",
  error_invalid: "Check the email address. It should look like name@example.com.",
  error_offline: "We can't reach the site. Check your internet connection and try again.",
  error_other: "Something went wrong on our side. Please try again.",
  error_retry: "Try again",
  error_google_cancelled: "Google sign-in was stopped. Try again, or use your email.",
  error_google_failed: "Google sign-in didn't work. Try again, or use your email.",
  error_google_use_email: "Please sign in to this address with an emailed code.",
};

export type Text = keyof typeof en;

const az: Record<Text, string> = {
  brand: "Job agent",
  language: "Dil",
  loading: "Yüklənir",
  cancel: "Ləğv et",

  welcome_title: "CV-nizi verin.\nUyğun işləri görün.",
  welcome_text: "Hansı texnologiya işlərinin sizə niyə uyğun olduğunu görün və hər biri üçün yazılmış CV və müraciət məktubu alın.",
  welcome_1: "Mürəkkəb formalar yoxdur. Bir neçə sadə sual var.",
  welcome_2: "Sizin adınızdan işəgötürənə heç nə göndərilmir.",
  welcome_3: "Bütün məlumatlarınızı istədiyiniz vaxt yükləyin və ya silin.",
  signin_title: "Başlayın və ya daxil olun",
  signin_text: "E-poçtunuza kod göndərəcəyik. Şifrə yadda saxlamaq lazım deyil.",
  signin_google: "Google ilə davam et",
  signin_or: "və ya",
  signin_email: "E-poçtunuz",
  signin_send: "Mənə kod göndər",
  signin_sending: "Göndərilir",
  signin_code_title: "E-poçtunuzu yoxlayın",
  signin_code_text: "{email} ünvanına 6 rəqəmli kod göndərdik. Kod 10 dəqiqə işləyir.",
  signin_code: "Kod",
  signin_open: "Davam et",
  signin_checking: "Yoxlanılır",
  signin_again: "Yeni kod göndər",
  signin_sent_again: "Yeni kod göndərdik. Köhnə kod artıq işləmir.",
  signin_change: "Başqa e-poçt istifadə et",

  nav_home: "Əsas səhifə",
  nav_account: "Hesab",
  home_title: "Daxil oldunuz",
  home_text: "Hesabınız hazırdır. Növbəti addım, CV əlavə etmək, hələ açıq deyil.",

  account_title: "Hesab",
  account_email: "Daxil olduğunuz ünvan",
  account_language_saved: "Dil yadda saxlanıldı",
  account_data_title: "Məlumatlarınız",
  account_data_text: "Haqqınızda saxladığımız hər şey bir faylda.",
  account_download: "Məlumatlarımı yüklə",
  account_signout: "Çıxış",
  account_delete_title: "Hesabı sil",
  account_delete_text: "Hesabınız və içindəki hər şey silinəcək. Bunu geri qaytarmaq olmur.",
  account_delete: "Hesabımı sil",
  account_delete_ask: "Hər şey silinsin?",
  account_delete_yes: "Bəli, hər şeyi sil",
  account_deleting: "Silinir",
  account_deleted: "Hesabınız və bütün məlumatlarınız silindi.",

  notfound_title: "Belə səhifə yoxdur",
  notfound_text: "Keçid köhnə və ya səhv ola bilər.",
  notfound_home: "Əsas səhifəyə keç",

  error_wrong_code: "Kod düzgün deyil və ya vaxtı keçib. Yoxlayın və ya yeni kod göndərin.",
  error_too_many_tries: "Həddən artıq cəhd. Bir saata qədər gözləyib yenidən cəhd edin.",
  error_email_failed: "Məktubu göndərmək olmadı. Bir neçə dəqiqədən sonra yenidən cəhd edin.",
  error_invalid: "E-poçt ünvanını yoxlayın. O, name@example.com kimi olmalıdır.",
  error_offline: "Sayta qoşulmaq olmur. İnternet bağlantınızı yoxlayıb yenidən cəhd edin.",
  error_other: "Bizim tərəfdə xəta baş verdi. Yenidən cəhd edin.",
  error_retry: "Yenidən cəhd et",
  error_google_cancelled: "Google ilə giriş dayandırıldı. Yenidən cəhd edin və ya e-poçtunuzdan istifadə edin.",
  error_google_failed: "Google ilə giriş alınmadı. Yenidən cəhd edin və ya e-poçtunuzdan istifadə edin.",
  error_google_use_email: "Bu ünvana e-poçta göndərilən kodla daxil olun.",
};

export const TEXTS = { en, az };
export type Language = keyof typeof TEXTS;
export const LANGUAGES: Record<Language, string> = { en: "English", az: "Azərbaycanca" };

const KEY = "language";

function firstLanguage(): Language {
  const saved = localStorage.getItem(KEY);
  if (saved && saved in TEXTS) return saved as Language;
  return navigator.language.toLowerCase().startsWith("az") ? "az" : "en";
}

type I18n = {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: Text, values?: Record<string, string>) => string;
};
const Context = createContext<I18n | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(firstLanguage);
  useEffect(() => {
    localStorage.setItem(KEY, language);
    document.documentElement.lang = language;
  }, [language]);
  const value = useMemo<I18n>(
    () => ({
      language,
      setLanguage,
      t: (key, values = {}) => TEXTS[language][key].replace(/\{(\w+)\}/g, (all, name) => values[name] ?? all),
    }),
    [language],
  );
  return <Context value={value}>{children}</Context>;
}

export function useI18n(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n needs a LanguageProvider");
  return value;
}

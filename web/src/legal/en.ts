import type { Documents } from "./Legal";

/** Drafts until a lawyer approves them (JOBWEB_LEGAL_REVIEWED_ON). Every statement must match what the code does. */
export const en: Documents = {
  privacy: [
    [
      "In short",
      "You give us your CV, and we use it only to find jobs for you and to write your applications.",
      "Nobody else sees your profile, your scores or your applications. We don't sell data, show ads or send anything to employers.",
      "You can download or delete everything at any time on the account page.",
    ],
    ["Who is responsible", "{operator}, {address}. Questions and requests: {contact}."],
    [
      "What we keep",
      "Your email address, your language and the day of your last visit. With Google sign-in, also your name and Google's number for your account.",
      "The facts from your CV, which can include your name, phone number, work, education and skills. If they aren't in English, also an English version of them.",
      "The CV file you uploaded last, so that you can download it or have it read again. We don't keep text that you paste, or the files of the CVs and letters we make for you.",
      "What you're looking for, your answers, your marks on jobs, the scores, and your applications with their texts and dates.",
      "How much AI help you used, how long it took and whether it worked.",
      "To stop abuse, a code made from your IP address or email, for up to one day. It can't be read back.",
    ],
    [
      "What to leave out",
      "Please don't add details about health, religion, politics, ethnic origin, sexual life or trade union membership. They aren't needed here. Remove them from your CV before you upload it.",
    ],
    [
      "Why we may use it",
      "To give you the service you asked for (GDPR Article 6(1)(b)).",
      "To keep the site safe and its cost under control, which is our legitimate interest (Article 6(1)(f)).",
    ],
    [
      "Who works for us",
      "Simaizeer runs the AI that reads your CV, compares jobs and writes texts. It passes them to a model from OpenAI in the USA. They get your whole CV each time you have it read, contact details included. Later they get your facts without your name, email and phone number.",
      "Simaizeer's servers are in the European Union and its database is in the United Arab Emirates. It deletes these texts about two hours after each step, but they can stay in its backups for up to 7 more days. OpenAI usually keeps them for up to 30 days to check for abuse, and doesn't train its models with them.",
      "Microsoft Azure runs our servers and our database in the European Union.",
      "SendGrid, a service of Twilio in the USA, sends our emails. It gets your email address and the text of the email, such as your sign-in code. It keeps most of this for up to 37 days, and some delivery records without your name for up to a year.",
      "Cloudflare stores your CV file in the European Union. Only our site can open it; there is no public link.",
      "Google confirms who you are, if you choose to sign in with Google.",
      "Data that leaves the European Union is protected by the EU's standard contractual clauses in our contracts.",
    ],
    [
      "How long we keep it",
      "Until you delete it or your account. If you don't visit for two years, we delete your account, and we email you 30 days before.",
      "Your CV file is deleted when you delete it, upload a new one or delete your account. If the storage can't be reached at that moment, we keep trying until the file is gone.",
      "Deleted data can stay in our backups for up to 14 more days. CV files aren't part of these backups.",
      "After an account is deleted, we keep only these numbers about its AI use, without any link to you.",
    ],
    [
      "Cookies",
      "One cookie keeps you signed in for up to 30 days. Signing in with Google uses a second one for 10 minutes. Your browser also remembers your language, and your email address while you wait for a code.",
      "There are no cookies for ads or statistics, so there is nothing to accept or refuse.",
    ],
    [
      "Scores",
      "AI gives jobs a score to show how well they may fit you. Only you see it. It decides nothing about you, and you can apply to any job.",
    ],
    [
      "Your rights",
      "You can see, correct, download and delete your data on this site. You can also ask us to limit how we use it, or object to it, at {contact}. We answer within one month.",
      "You can complain to the data protection authority where you live.",
    ],
    ["Changes", "If we change something important here, we'll tell you by email before it applies."],
  ],
  terms: [
    [
      "What this site does",
      "It shows tech jobs from companies' public job boards, compares them with your CV and helps you write applications. {operator} runs it.",
      "The site never applies for you. You check, change and send everything yourself.",
    ],
    [
      "Who can use it",
      "You must be 18 or older, and the email address must be yours.",
      "The AI isn't available in some countries, including Russia, Belarus, China and Iran. Please don't use the site from a country that OpenAI doesn't support.",
    ],
    [
      "What we ask of you",
      "Add only your own CV, and only what is true.",
      "Read every text before you send it. AI makes mistakes, and what you send to an employer is your responsibility.",
      "Don't open several accounts to get around the limits, copy the job list automatically, or try to break the site.",
    ],
    [
      "What we can't promise",
      "Scores and texts are suggestions, not advice about your career, law or visas.",
      "Adverts come from the companies. They can be old, wrong or already filled. Check them on the company's own page.",
      "We don't work for these companies and can't promise you an interview or a job.",
    ],
    [
      "Cost and limits",
      "The site is free. AI help has limits for each person and for the whole site. When a limit is reached, the site still works without AI.",
    ],
    ["Your texts", "Your CV, letters and answers stay yours. You allow us to process them only to run this service for you."],
    [
      "Ending it",
      "You can delete your account at any time. We can close an account that breaks these rules. We'll tell you why, unless the law forbids it.",
      "If we stop the site, we'll tell you by email at least 30 days before, so you can download your data.",
    ],
    [
      "Responsibility",
      "We're responsible for damage we cause on purpose or through serious carelessness, and wherever the law doesn't let us limit it. Your rights as a consumer stay as they are.",
    ],
    ["Contact", "{operator}, {address}, {contact}."],
  ],
  ai: [
    ["Which AI", "This site uses a model made by OpenAI, which Simaizeer runs for us. You are not talking to a person."],
    [
      "What it does",
      "It reads your CV and turns it into a profile that you check.",
      "It translates the lines of your CV into English if they are in another language. You check these too.",
      "It compares jobs with your profile, gives each a score and explains why.",
      "It writes a CV, a letter and answers for a job, when you ask for it.",
    ],
    [
      "What it doesn't do",
      "It doesn't decide anything about you, contact employers or send applications. Employers never see your scores from us.",
    ],
    [
      "How we check it",
      "Each fact it reads must be found in your CV, or we ask you about it.",
      "A program compares the CVs and letters it writes with your facts. If a text says more than they do, you must confirm it or remove it before you can download the file.",
      "These checks don't find everything, so please read the texts yourself.",
    ],
    [
      "Questions we keep away from it",
      "Personal and legal questions on a form, such as gender, disability or consent, are never sent to the AI. You answer them yourself on the employer's page.",
    ],
    ["Without AI", "You can fill in your profile yourself, look through all jobs and download your CV without any AI."],
    ["If something is wrong", "Write to {contact}. A person reads it."],
  ],
};

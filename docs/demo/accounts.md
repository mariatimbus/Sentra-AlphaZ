# Conturi demo și taguri

Șase conturi Supabase, cu parole distincte și câte o brățară activă:

| Email | Rol | Etichete |
|---|---|---|
| admin.operations@demo.sentra.test | admin | operations, supervisor |
| admin.security@demo.sentra.test | admin | security, supervisor |
| user.medical@demo.sentra.test | volunteer | medical, field |
| user.security@demo.sentra.test | volunteer | security, field |
| user.logistics@demo.sentra.test | volunteer | logistics, field |
| user.technical@demo.sentra.test | volunteer | technical, field |

Toate au și eticheta `demo`, în metadatele contului. Etichetele descriu echipa;
permisiunile din aplicație sunt date de rolul `admin` sau `volunteer`.

Parolele și codurile NDEF se află în `.local/demo-accounts.md`, ignorat de Git,
alături de manifestul JSON pentru verificări automate. Adresele `.test` sunt
rezervate pentru testare și nu primesc email; conturile sunt confirmate la creare.
Conturile demo sunt pentru consola Supabase, nu identități BLE provizionate în hub.

## Login și brățări

1. Deschide `https://sentra-command-center.vercel.app/app` și autentifică-te cu
   emailul și parola din fișierul privat.
2. Introdu codul brățării la **Wristband code** și apasă **Verify**, sau scanează
   un tag fizic scris anterior cu textul NDEF `sentra:wb:<cod>`.
3. Adminii pot gestiona roluri și emite/revoca brățări în **Wristbands**.
   Utilizatorii obișnuiți pot verifica o brățară, dar nu pot emite altele.

Nu au fost scrise taguri fizice. Dacă emiți o brățară nouă din aplicație, codul
vechi din fișierul privat este revocat; păstrează noul cod în siguranță.

## Reproducere și verificare

Din rădăcina proiectului, cu cheile locale existente:

```sh
# Doar verifică proiectul și numărul conturilor:
node --env-file=.env.supabase-secrets --env-file=apps/web/.env scripts/provision-demo-accounts.mjs

# Creează/reia conturile demo și verifică loginul, tagurile și regulile de acces:
node --env-file=.env.supabase-secrets --env-file=apps/web/.env scripts/provision-demo-accounts.mjs --apply

# Verifică două roluri în interfața publicată, fără cheie secretă de server:
cd apps/web
node scripts/verify-demo-accounts.mjs
```

Scriptul păstrează parolele și codurile existente la rerulare și refuză să
suprascrie un cont preexistent fără manifestul privat corespunzător. Nu trimite emailuri.

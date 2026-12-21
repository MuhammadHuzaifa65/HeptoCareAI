# HepatoCare AI — Google OAuth Setup Guide

HepatoCare AI integrates real Google OAuth via Supabase Authentication. Follow these steps to configure Google Sign-In for your deployment.

---

## 1. Create a Project in Google Cloud Console

1. Navigate to the [Google Cloud Console](https://console.cloud.google.com/).
2. Click the project dropdown at the top and select **New Project**.
3. Name your project (e.g., `HepatoCare-AI-Auth`) and click **Create**.

---

## 2. Configure OAuth Consent Screen

1. In the Google Cloud Console, navigate to **APIs & Services** -> **OAuth consent screen**.
2. Select **External** user type and click **Create**.
3. Fill in the required application details:
   - **App name**: `HepatoCare AI`
   - **User support email**: Your support email address
   - **Developer contact information**: Your email address
4. Click **Save and Continue**.
5. On the **Scopes** page, click **Add or Remove Scopes**:
   - Select `.../auth/userinfo.email`
   - Select `.../auth/userinfo.profile`
   - Select `openid`
6. Click **Update** and then **Save and Continue**.
7. If testing, add your test email accounts under **Test users**.

---

## 3. Create OAuth 2.0 Client Credentials

1. Go to **APIs & Services** -> **Credentials**.
2. Click **Create Credentials** -> **OAuth client ID**.
3. Set **Application type** to **Web application**.
4. Set **Name** to `HepatoCare AI Web Client`.
5. Under **Authorized JavaScript origins**, add:
   ```
   http://localhost:5173
   https://your-supabase-project-id.supabase.co
   ```
6. Under **Authorized redirect URIs**, add the callback URL from your Supabase Dashboard:
   ```
   https://your-supabase-project-id.supabase.co/auth/v1/callback
   ```
   *(Find this exact URL in Supabase Dashboard -> Authentication -> Providers -> Google)*
7. Click **Create**.
8. Copy the generated **Client ID** and **Client Secret**.

---

## 4. Enable Google Provider in Supabase

1. Open your **Supabase Dashboard** -> **Authentication** -> **Providers**.
2. Locate **Google** in the list and toggle it to **Enabled**.
3. Paste the **Client ID** and **Client Secret** obtained from Google Cloud Console.
4. Click **Save**.

---

## 5. Verify Frontend Integration

When a user clicks **"Continue with Google"** on the HepatoCare AI sign-in or sign-up screen:
1. The frontend invokes:
   ```typescript
   await supabase.auth.signInWithOAuth({
     provider: 'google',
     options: {
       redirectTo: `${window.location.origin}/auth/callback`,
     },
   })
   ```
2. The user is redirected to Google's consent screen.
3. Upon approval, Google redirects back to Supabase, which completes the session exchange and redirects to `/auth/callback`.
4. `OAuthCallback.tsx` checks whether the user's profile has been initialized and redirects seamlessly into `/dashboard`.

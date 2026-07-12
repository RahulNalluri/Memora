type DevelopmentTokenResponse = {
  access_token: string;
  token_type: string;
  expires_at: string;
};

type InMemoryAuthSession = {
  accessToken: string;
  expiresAtMs: number;
};

const TOKEN_EXPIRY_BUFFER_MS = 30_000;

let currentSession: InMemoryAuthSession | null = null;
let pendingSessionRequest: Promise<InMemoryAuthSession> | null = null;

function isSessionUsable(
  session: InMemoryAuthSession | null,
): session is InMemoryAuthSession {
  return Boolean(
    session &&
      session.accessToken &&
      session.expiresAtMs > Date.now() + TOKEN_EXPIRY_BUFFER_MS,
  );
}

function authHeaders(
  init: RequestInit,
  accessToken: string,
): Headers {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${accessToken}`);
  return headers;
}

async function requestDevelopmentSession(
  apiBaseUrl: string,
  signal?: AbortSignal | null,
): Promise<InMemoryAuthSession> {
  const response = await fetch(
    `${apiBaseUrl}/auth/development-token`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
      signal,
    },
  );

  if (!response.ok) {
    throw new Error(
      "Memora could not start the authenticated admin session.",
    );
  }

  const payload = (await response.json()) as DevelopmentTokenResponse;
  const expiresAtMs = Date.parse(payload.expires_at);

  if (
    !payload.access_token ||
    payload.token_type.toLowerCase() !== "bearer" ||
    !Number.isFinite(expiresAtMs)
  ) {
    throw new Error("Memora returned an invalid authentication session.");
  }

  return {
    accessToken: payload.access_token,
    expiresAtMs,
  };
}

async function getDevelopmentSession(
  apiBaseUrl: string,
  signal?: AbortSignal | null,
): Promise<InMemoryAuthSession> {
  if (isSessionUsable(currentSession)) {
    return currentSession;
  }

  if (!pendingSessionRequest) {
    pendingSessionRequest = requestDevelopmentSession(apiBaseUrl, signal)
      .then((session) => {
        currentSession = session;
        return session;
      })
      .finally(() => {
        pendingSessionRequest = null;
      });
  }

  return pendingSessionRequest;
}

export function clearAuthSession(): void {
  currentSession = null;
}

export async function authenticatedFetch(
  apiBaseUrl: string,
  path: string,
  init: RequestInit,
): Promise<Response> {
  const session = await getDevelopmentSession(apiBaseUrl, init.signal);
  const requestInit: RequestInit = {
    ...init,
    headers: authHeaders(init, session.accessToken),
  };
  let response = await fetch(`${apiBaseUrl}${path}`, requestInit);

  if (response.status !== 401) {
    return response;
  }

  clearAuthSession();
  const refreshedSession = await getDevelopmentSession(
    apiBaseUrl,
    init.signal,
  );
  response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers: authHeaders(init, refreshedSession.accessToken),
  });

  return response;
}

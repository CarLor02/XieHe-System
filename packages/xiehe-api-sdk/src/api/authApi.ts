import type { HttpApi } from '@stellarmesh/sdk';
import type {
  LoginResult,
  PasswordChange,
  RefreshTokenResult,
  TokenRefresh,
  UserLogin,
} from '@xiehe/api-contracts/generated';

export function createAuthApi(http: HttpApi) {
  return {
    requestLogin: http.post<UserLogin, LoginResult>('/api/v1/auth/login', {
      auth: false,
    }),
    requestLogout: http.post<void, null>('/api/v1/auth/logout', {
      auth: false,
    }),
    requestChangePassword: http.post<PasswordChange, null>(
      '/api/v1/auth/password/change'
    ),
    requestRefreshToken: http.post<TokenRefresh, RefreshTokenResult>(
      '/api/v1/auth/refresh',
      { auth: false }
    ),
  };
}

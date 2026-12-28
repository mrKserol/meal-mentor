import { useEffect, useState, type ImgHTMLAttributes } from "react";
import { authClient } from "../api/authApi";
import { useAuth } from "../hooks/useAuth";
import { privateMediaPath } from "../utils/privateMedia";

export function PrivatePhoto({ src, ...props }: ImgHTMLAttributes<HTMLImageElement>) {
  const { getAccessToken, user } = useAuth();
  const path = src && privateMediaPath(src);
  const [image, setImage] = useState<{ path: string; viewer: number; url: string }>();
  useEffect(() => {
    const token = getAccessToken();
    if (!token || !path || !user) return;
    const controller = new AbortController();
    let url: string | undefined;
    void authClient.get<Blob>(path, {
      headers: { Authorization: `Bearer ${token}` },
      responseType: "blob", signal: controller.signal,
    }).then(({ data }) => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(data);
      setImage({ path, viewer: user.id, url });
    }).catch(() => {
      if (!controller.signal.aborted) setImage(undefined);
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [getAccessToken, user?.id, path]);
  const local = src?.startsWith("data:image/") ? src : undefined;
  const url = image && image.viewer === user?.id && image.path === path ? image.url : local;
  return url ? <img {...props} src={url} /> : null;
}

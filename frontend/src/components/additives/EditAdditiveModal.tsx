import type { AdditiveItem } from "../../types/additives";
import { CreateAdditiveModal } from "./CreateAdditiveModal";

type Props = {
  open: boolean;
  accessToken: string;
  additive: AdditiveItem | null;
  onClose: () => void;
  onSaved: () => void;
  readOnly?: boolean;
};

export function EditAdditiveModal({ additive, ...props }: Props) {
  return additive && <CreateAdditiveModal {...props} additive={additive}/>;
}

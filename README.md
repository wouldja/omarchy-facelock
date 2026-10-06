# Face unlock

Omarchy bar widget for [facelock](https://github.com/tyvsmith/facelock). It enrolls a local account, or adds another face to an account that is already enrolled.

A second face is how a different pair of glasses, or no glasses, still unlocks the screen. Facelock replaces a face when the new capture uses the same label, and keeps it when the label is new. The panel says so when the typed label is already stored.

The account has to exist already. This plugin does not create Linux users, and it does not install facelock. `facelock setup` has to be finished first, including the camera, models, and encryption key.

Showing, adding, and removing faces asks for an administrator password through `pkexec`. The plugin process stays the logged-in user. It starts `facelock` with an argument list and does not pass the label or the account name through a shell. A label may contain letters, numbers, spaces, dots, hyphens, and underscores.

## Install

```sh
omarchy plugin add https://github.com/wouldja/omarchy-facelock.git --enable
```

The face icon lands on the right of the bar. Open it, pick the account, and choose **Enroll user** or **Add face**. Approve the password prompt, then look at the camera and turn your head slowly. **Show faces** lists what is stored. **Remove** asks you to confirm in the panel before it deletes that face.

From a checkout of this directory, the same plugin can be linked instead of copied:

```sh
ln -s "$PWD" ~/.config/omarchy/plugins/io.github.wouldja.facelock
omarchy-shell shell rescanPlugins
omarchy plugin enable io.github.wouldja.facelock --section right
```

## Remove

```sh
omarchy plugin remove io.github.wouldja.facelock
```

Removing the plugin leaves enrolled faces in place. Delete a face from the panel, or with `sudo facelock remove <id>`.

## License

MIT. See [LICENSE](LICENSE).

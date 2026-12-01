import java.io.FileInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import com.jpexs.decompiler.flash.SWF;
import com.jpexs.decompiler.flash.tags.DefineSpriteTag;
import com.jpexs.decompiler.flash.types.RECT;
import com.jpexs.decompiler.flash.exporters.commonshape.Matrix;

/** Render a source map layer at its original world origin, without export cropping. */
public class RenderVolcanoMaps {
    public static void main(String[] args) throws Exception {
        SWF swf;
        try (var stream = new FileInputStream(args[0])) {
            swf = new SWF(stream, true);
        }
        Path destination = Path.of(args[1]);
        Files.createDirectories(destination);
        RECT bounds = new RECT(0, 32000, 0, 12000);
        for (int i = 2; i < args.length; i++) {
            String[] item = args[i].split(":", 2);
            DefineSpriteTag sprite = (DefineSpriteTag) swf.getCharacter(Integer.parseInt(item[0]));
            var image = SWF.frameToImageGet(sprite.getTimeline(), 0, 0,
                null, 0, bounds, new Matrix(), null, null, 1.0, true, 0);
            if (!ImageIO.write(image.getBufferedImage(), "png", destination.resolve(item[1]).toFile())) {
                throw new IllegalStateException("No PNG writer available");
            }
        }
    }
}

package zingg.spark.core.documenter;

import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;

import org.apache.hadoop.fs.FileSystem;
import org.apache.hadoop.fs.Path;
import org.apache.spark.sql.SparkSession;

/**
 * Writes documents through the Hadoop file system of the Spark session,
 * the same way Spark writes data. This works for local paths, cloud storage
 * and Databricks Unity Catalog Volumes, where java.io writes are not permitted.
 */
public class SparkDocumentFileHelper {

	private SparkDocumentFileHelper() {
	}

	public static Writer getWriter(SparkSession session, String fileName) throws IOException {
		Path path = new Path(fileName);
		FileSystem fs = path.getFileSystem(session.sparkContext().hadoopConfiguration());
		return new OutputStreamWriter(fs.create(path, true), StandardCharsets.UTF_8);
	}

	public static void createDir(SparkSession session, String dirName) throws IOException {
		Path path = new Path(dirName);
		FileSystem fs = path.getFileSystem(session.sparkContext().hadoopConfiguration());
		if (!fs.exists(path)) {
			fs.mkdirs(path);
		}
	}
}

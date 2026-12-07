# institutions_export.rb -- READ ONLY. Dumps the institutions table verbatim.
require 'json'
puts "columns: #{Institution.column_names.inspect}"
# OUT_PREFIX (set by gender/run_readonly_export.sh, 2026-12-07) names the file "<prefix>_institutions.jsonl".
OUT = ENV['OUT_PREFIX'] ? "#{ENV['OUT_PREFIX']}_institutions.jsonl" : Rails.root.join('tmp', 'institutions.jsonl')
File.open(OUT, 'w') { |i_f| Institution.find_each { |i| i_f.puts i.attributes.to_json } }
puts "wrote #{Institution.count} rows to #{OUT}"
